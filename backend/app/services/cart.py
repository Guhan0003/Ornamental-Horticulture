"""
A signed-in customer's cart: the rules, the totals and the merge at sign-in.

The phone's My list *becomes* the cart (ACCOUNTS_AND_ORDERS.md §3), so the rules
are its rules, from frontend/src/lib/list.js: at most 15 plants, at most 9 of
each, a sold-out plant stays in the cart (so the customer can see it and take it
out) but is not counted, and a plant without a price is "price on request".

Nothing about a price is stored. Every answer reads today's price and stock from
the variant (rule 3, "the server decides the price"), and says what is wrong
with each line, so the cart page can show it and checkout can refuse it.

A plant taken off the site leaves every cart it was in: its variants are deleted
with it, and their cart lines with them (ON DELETE CASCADE). The same happens to
a size the shop stops selling. There is nothing left to sell, so nothing is kept
and nothing needs reporting. A merge that names such a plant reports it in
`skipped`.
"""

from datetime import datetime, timezone
from typing import NoReturn

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.models.cart import Cart, CartItem
from app.models.customer import User
from app.models.plant import Plant
from app.models.plant_variant import PlantVariant
from app.schemas.cart import MergeItem
from app.services.variants import effective_availability

# Keep in step with frontend/src/lib/list.js.
MAX_ITEMS = 15
MAX_QTY = 9

DEFAULT_CURRENCY = "INR"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _refuse(code: int, detail: str) -> NoReturn:
    raise HTTPException(status_code=code, detail=detail)


def clamp_quantity(value: int) -> int:
    """Into 1–9, as the phone's list brings a quantity back into range."""
    return min(MAX_QTY, max(1, value))


# ---------------------------------------------------------------- reading


def _find_cart(db: Session, user: User) -> Cart | None:
    return db.scalar(select(Cart).where(Cart.user_id == user.id))


def _cart_for_writing(db: Session, user: User) -> Cart:
    """Their cart, made the first time they put something in it."""
    cart = _find_cart(db, user)
    if cart is not None:
        return cart
    cart = Cart(user_id=user.id)
    db.add(cart)
    try:
        db.flush()
    except IntegrityError:
        # Two of their devices made one at the same moment; use the one that won.
        # Nothing else has been written in this transaction yet, so nothing is lost.
        db.rollback()
        cart = _find_cart(db, user)
    return cart


def _lines(db: Session, cart: Cart) -> list[CartItem]:
    """Every line with its size and plant, in the order they were added."""
    return list(
        db.scalars(
            select(CartItem)
            .where(CartItem.cart_id == cart.id)
            .options(
                # Inner joins: a line whose size is gone is not shown. On Postgres
                # there is never one (ON DELETE CASCADE); a local SQLite database
                # without foreign keys switched on can leave one behind.
                joinedload(CartItem.variant, innerjoin=True)
                .joinedload(PlantVariant.plant, innerjoin=True)
                # The card needs three columns, not the profile and deep dive.
                .load_only(Plant.slug, Plant.common_name, Plant.image)
            )
            .order_by(CartItem.added_at, CartItem.id)
        )
    )


def _count_lines(db: Session, cart: Cart) -> int:
    return db.scalar(
        select(func.count()).select_from(CartItem).where(CartItem.cart_id == cart.id)
    )


def line_problems(variant: PlantVariant, quantity: int) -> list[dict]:
    """
    What keeps this line from being ordered as it is. A sold-out line has only
    that problem: its price and stock no longer matter.
    """
    if effective_availability(variant) == "sold_out":
        return [
            {
                "code": "sold_out",
                "message": "Sold out. Remove it, or save it for later to hear when it is back.",
            }
        ]

    problems = []
    if variant.price_minor is None:
        problems.append(
            {
                "code": "price_on_request",
                "message": "Price on request. Ask the shop for a price before ordering this one.",
            }
        )
    stock = variant.stock_quantity
    if stock is not None and quantity > stock:
        problems.append(
            {
                "code": "limited_stock",
                "message": f"Only {stock} left. Lower the quantity to {stock} to order it.",
                "available": stock,
            }
        )
    return problems


def _image(plant: Plant) -> dict:
    image = plant.image or {}
    return {
        "url": image.get("url", ""),
        "alt": image.get("alt", ""),
        "background": image.get("background", ""),
    }


def _line(item: CartItem) -> dict:
    variant = item.variant
    plant = variant.plant
    priced = variant.price_minor is not None
    return {
        "variant_id": variant.id,
        "plant": {"slug": plant.slug, "common_name": plant.common_name, "image": _image(plant)},
        "variant": {
            "label": variant.label,
            "is_default": variant.is_default,
            "price_note": variant.price_note,
        },
        "unit_price_minor": variant.price_minor,
        "original_price_minor": variant.original_price_minor,
        "currency": variant.currency,
        "quantity": item.quantity,
        "line_total_minor": variant.price_minor * item.quantity if priced else None,
        "availability": effective_availability(variant),
        "stock_quantity": variant.stock_quantity,
        "added_at": item.added_at,
        "problems": line_problems(variant, item.quantity),
    }


def read(db: Session, user: User, notices: list[dict] | None = None) -> dict:
    """
    The cart as the API returns it, at today's prices.

    The subtotal and the count leave out sold-out lines, and the subtotal leaves
    out lines with no price, exactly as My list's totals do. Checkout is ready
    only with at least one line and nothing wrong with any of them.
    """
    cart = _find_cart(db, user)
    lines = [_line(item) for item in (_lines(db, cart) if cart else [])]

    subtotal = 0
    pieces = 0
    currency = None
    problems = []
    for line in lines:
        problems.extend({**problem, "variant_id": line["variant_id"]} for problem in line["problems"])
        if line["availability"] == "sold_out":
            continue
        pieces += line["quantity"]
        if line["line_total_minor"] is not None:
            subtotal += line["line_total_minor"]
            currency = currency or line["currency"]

    return {
        "lines": lines,
        "subtotal_minor": subtotal,
        "currency": currency or DEFAULT_CURRENCY,
        "item_count": pieces,
        "checkout_ready": bool(lines) and not problems,
        "problems": problems,
        "notices": notices or [],
    }


# ---------------------------------------------------------------- changing it


def _capped(variant: PlantVariant, wanted: int) -> int:
    """
    At most 9, and at most what the shop has when it counts. A counted size with
    none left is not capped at zero: it is sold out, and its line says so.
    """
    quantity = min(wanted, MAX_QTY)
    stock = variant.stock_quantity
    if stock is not None and stock > 0:
        quantity = min(quantity, stock)
    return quantity


def _capped_notice(variant: PlantVariant, quantity: int) -> dict:
    if variant.stock_quantity is not None and quantity == variant.stock_quantity:
        message = f"Only {quantity} left, so your cart has {quantity}."
    else:
        message = f"You can have up to {MAX_QTY} of each plant, so your cart has {quantity}."
    return {
        "code": "quantity_capped",
        "variant_id": variant.id,
        "quantity": quantity,
        "message": message,
    }


def _touch(cart: Cart) -> None:
    # The cart row itself rarely changes; its lines do.
    cart.updated_at = _now()


def set_quantity(db: Session, user: User, variant_id: int, quantity: int) -> dict:
    """
    Put this many of a size in the cart, adding the line if it is new. Zero takes
    it out. When the shop counts its stock, a larger number is brought down to
    what it has, and the answer says so.
    """
    if quantity == 0:
        return remove(db, user, variant_id)
    if not 1 <= quantity <= MAX_QTY:
        _refuse(422, f"Choose between 1 and {MAX_QTY} of each plant.")

    variant = db.get(PlantVariant, variant_id)
    if variant is None:
        _refuse(status.HTTP_404_NOT_FOUND, "That plant is no longer in the shop.")
    if effective_availability(variant) == "sold_out":
        _refuse(status.HTTP_409_CONFLICT, "This plant is sold out.")

    cart = _cart_for_writing(db, user)
    item = db.scalar(
        select(CartItem).where(CartItem.cart_id == cart.id, CartItem.variant_id == variant_id)
    )
    if item is None and _count_lines(db, cart) >= MAX_ITEMS:
        _refuse(
            422,
            f"Your cart can hold up to {MAX_ITEMS} plants. Remove one to add another.",
        )

    notices = []
    capped = _capped(variant, quantity)
    if capped < quantity:
        notices.append(_capped_notice(variant, capped))

    if item is None:
        db.add(CartItem(cart_id=cart.id, variant_id=variant_id, quantity=capped))
    else:
        item.quantity = capped
    _touch(cart)
    db.commit()
    return read(db, user, notices)


def remove(db: Session, user: User, variant_id: int) -> dict:
    """Take a size out of the cart. Already gone is not an error."""
    cart = _find_cart(db, user)
    if cart is not None:
        item = db.scalar(
            select(CartItem).where(CartItem.cart_id == cart.id, CartItem.variant_id == variant_id)
        )
        if item is not None:
            db.delete(item)
            _touch(cart)
            db.commit()
    return read(db, user)


def clear(db: Session, user: User) -> dict:
    """Empty the cart. The cart itself stays, ready for next time."""
    cart = _find_cart(db, user)
    if cart is not None:
        for item in db.scalars(select(CartItem).where(CartItem.cart_id == cart.id)):
            db.delete(item)
        _touch(cart)
        db.commit()
    return read(db, user)


# ---------------------------------------------------------------- the merge at sign-in


def _sizes_for(
    db: Session, slugs: set[str]
) -> tuple[dict[str, int], dict[int, PlantVariant], dict[int, PlantVariant]]:
    """For these slugs: plant ids by slug, every size by id, and each plant's default."""
    plant_ids = dict(db.execute(select(Plant.slug, Plant.id).where(Plant.slug.in_(slugs))).all())
    sizes = {
        variant.id: variant
        for variant in db.scalars(
            select(PlantVariant).where(PlantVariant.plant_id.in_(plant_ids.values()))
        )
    }
    defaults = {variant.plant_id: variant for variant in sizes.values() if variant.is_default}
    return plant_ids, sizes, defaults


def merge(db: Session, user: User, items: list[MergeItem]) -> dict:
    """
    Add the phone's list to the cart, at sign-in.

    Quantities are *added* to lines already there, then capped at 9 and at the
    stock the shop counts. An entry without a size means the plant's default, which
    is all a phone's list has ever known. Sold-out plants are merged too, and
    flagged, because My list keeps them. A plant that is not in the shop, a size it
    no longer has, and anything past the 15-plant limit are left out and listed in
    `skipped`.

    Because it adds, calling it twice with the same list doubles the quantities
    (up to the caps). The phone must clear its own list once a merge succeeds;
    from then on the server's cart is the truth.
    """
    plant_ids, sizes, defaults = _sizes_for(db, {item.slug for item in items})

    cart = _find_cart(db, user)
    lines = {}
    if cart is not None:
        lines = {
            line.variant_id: line
            for line in db.scalars(select(CartItem).where(CartItem.cart_id == cart.id))
        }

    skipped: list[dict] = []
    notices: dict[int, dict] = {}

    def skip(slug: str, reason: str) -> None:
        entry = {"slug": slug, "reason": reason}
        if entry not in skipped:
            skipped.append(entry)

    for entry in items:
        plant_id = plant_ids.get(entry.slug)
        if plant_id is None:
            skip(entry.slug, "not_found")
            continue

        if entry.variant_id is None:
            variant = defaults.get(plant_id)
        else:
            variant = sizes.get(entry.variant_id)
            if variant is not None and variant.plant_id != plant_id:
                variant = None
        if variant is None:
            skip(entry.slug, "size_not_found")
            continue

        line = lines.get(variant.id)
        if line is None:
            if len(lines) >= MAX_ITEMS:
                skip(entry.slug, "cart_full")
                continue
            if cart is None:
                cart = _cart_for_writing(db, user)
            line = CartItem(cart_id=cart.id, variant_id=variant.id, quantity=0)
            db.add(line)
            lines[variant.id] = line

        wanted = line.quantity + clamp_quantity(entry.quantity)
        line.quantity = _capped(variant, wanted)
        if line.quantity < wanted:
            notices[variant.id] = _capped_notice(variant, line.quantity)
        else:
            notices.pop(variant.id, None)

    if cart is not None:
        _touch(cart)
        db.commit()
    return {**read(db, user, list(notices.values())), "skipped": skipped}


# ---------------------------------------------------------------- the account going


def delete_for(db: Session, user: User) -> None:
    """Their cart and its lines, when the account is deleted. The caller commits."""
    cart = _find_cart(db, user)
    if cart is not None:
        for item in db.scalars(select(CartItem).where(CartItem.cart_id == cart.id)):
            db.delete(item)
        db.delete(cart)
