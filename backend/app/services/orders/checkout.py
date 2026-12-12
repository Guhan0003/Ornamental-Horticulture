"""
The review page's preview, and placing an order: from the customer's server
cart, or ("Buy now", from a plant's page) one plant on its own, leaving the cart
as it was.

The server decides the price (ACCOUNTS_AND_ORDERS.md §1, rule 3): both read
today's prices and stock from the variants, with the cart's own rules for what
is wrong with a line (services/cart.py). The total the customer saw comes back
with the order, and a different total today is a 409 with the fresh preview
rather than a surprise.

Placing is one transaction: number, order, lines, stock, timeline, cart emptied.
Either all of it happens or none of it.
"""

import logging
from datetime import datetime, timezone
from typing import NamedTuple, NoReturn

from fastapi import HTTPException, status
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.core.config import settings
from app.models.cart import Cart, CartItem
from app.models.customer import Address, User
from app.models.order import Order, OrderItem
from app.models.plant import Plant
from app.models.plant_variant import PlantVariant
from app.services.accounts import addresses, profile
from app.services.cart import DEFAULT_CURRENCY, line_problems
from app.services.orders import cancelling, emails, money, numbering, stock
from app.services.orders import statuses as s
from app.services.variants import effective_availability

logger = logging.getLogger("stomatalworld.orders")

CART_EMPTY = "cart_empty"
CART_PROBLEMS = "cart_problems"
PRICE_CHANGED = "price_changed"
PHONE_REQUIRED = profile.PHONE_REQUIRED
EMAIL_REQUIRED = profile.EMAIL_REQUIRED
ADDRESS_REQUIRED = "address_required"
NAME_REQUIRED = "name_required"
PLANT_UNAVAILABLE = "plant_unavailable"

# The payment modes a checkout can run in.
BUILT_MODES = ("none", "simulated", "payu", "razorpay")
CHECKOUT_OFF = "checkout_off"


def ensure_checkout_on() -> None:
    """
    503 checkout_off while CHECKOUT_ENABLED is off: the shop takes orders on
    WhatsApp only. Orders already placed can still be read, paid and cancelled.
    """
    if not settings.CHECKOUT_ENABLED:
        _refuse(
            CHECKOUT_OFF,
            "Ordering here isn't open yet. Please send your order on WhatsApp.",
            http=status.HTTP_503_SERVICE_UNAVAILABLE,
        )


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _refuse(code: str, message: str, http: int = status.HTTP_409_CONFLICT, **extra) -> NoReturn:
    raise HTTPException(status_code=http, detail={"code": code, "message": message, **extra})


# ---------------------------------------------------------------- what is being ordered


class Line(NamedTuple):
    """
    One size of one plant to order, and how many: "Buy now"'s one plant. Shaped
    like a cart line (CartItem), so everything below reads both the same way.
    """

    variant: PlantVariant
    quantity: int


def _buy_now_lines(db: Session, buy_now) -> list[Line]:
    """
    "Buy now": the plant at `buy_now.slug`, in the size `variant_id` (or its
    default), `quantity` of it. 404 plant_unavailable when there is no such plant
    or size any more.
    """
    query = (
        select(PlantVariant)
        .join(Plant, Plant.id == PlantVariant.plant_id)
        .where(Plant.slug == buy_now.slug)
        .options(joinedload(PlantVariant.plant, innerjoin=True))
    )
    if buy_now.variant_id is None:
        query = query.where(PlantVariant.is_default.is_(True))
    else:
        query = query.where(PlantVariant.id == buy_now.variant_id)
    variant = db.scalar(query)
    if variant is None:
        _refuse(
            PLANT_UNAVAILABLE,
            "This plant isn't on sale any more.",
            http=status.HTTP_404_NOT_FOUND,
        )
    return [Line(variant, buy_now.quantity)]


def _cant_order(buy_now) -> str:
    if buy_now is not None:
        return "This plant can't be ordered as it is."
    return "Some plants in your cart can't be ordered as they are."


# ---------------------------------------------------------------- the cart, read for ordering


def _cart(db: Session, user: User, *, lock: bool = False) -> Cart | None:
    query = select(Cart).where(Cart.user_id == user.id)
    if lock:
        # A second checkout from another tab waits here until the first has
        # emptied the cart, then finds it empty, rather than ordering it twice.
        query = query.with_for_update()
    return db.scalar(query)


def _cart_lines(db: Session, cart: Cart | None) -> list[CartItem]:
    if cart is None:
        return []
    return list(
        db.scalars(
            select(CartItem)
            .where(CartItem.cart_id == cart.id)
            .options(
                joinedload(CartItem.variant, innerjoin=True).joinedload(
                    PlantVariant.plant, innerjoin=True
                )
            )
            .order_by(CartItem.added_at, CartItem.id)
        )
    )


def _image_url(plant) -> str:
    return (plant.image or {}).get("url", "")


def _preview_line(item: CartItem) -> dict:
    variant = item.variant
    plant = variant.plant
    problems = line_problems(variant, item.quantity)
    priced = variant.price_minor is not None
    return {
        "variant_id": variant.id,
        "plant_slug": plant.slug,
        "plant_name": plant.common_name,
        "variant_label": variant.label,
        "image_url": _image_url(plant),
        "unit_price_minor": variant.price_minor,
        "original_price_minor": variant.original_price_minor,
        "quantity": item.quantity,
        "line_total_minor": variant.price_minor * item.quantity if priced else None,
        "problem": problems[0] if problems else None,
        "_sold_out": effective_availability(variant) == "sold_out",
        "_currency": variant.currency,
    }


def _totals(lines: list[dict]) -> dict:
    """As the cart counts: sold-out lines add nothing, unpriced lines add pieces only."""
    subtotal = 0
    pieces = 0
    currency = None
    for line in lines:
        if line["_sold_out"]:
            continue
        pieces += line["quantity"]
        if line["line_total_minor"] is not None:
            subtotal += line["line_total_minor"]
            currency = currency or line["_currency"]
    delivery = 0
    return {
        "item_count": pieces,
        "subtotal_minor": subtotal,
        "delivery_fee_minor": delivery,
        "total_minor": subtotal + delivery,
        "currency": currency or DEFAULT_CURRENCY,
    }


def _public(line: dict) -> dict:
    return {key: value for key, value in line.items() if not key.startswith("_")}


def payment_mode() -> str:
    return settings.PAYMENT_PROVIDER


def _address_for(db: Session, user: User, address_id: int | None) -> Address | None:
    """The address asked for (theirs, live, or 404), or else their default."""
    if address_id is not None:
        return addresses.get_own(db, user, address_id)
    live = addresses.list_live(db, user)
    return live[0] if live else None


def _build_preview(
    db: Session, user: User, items: list[CartItem] | list[Line], address: Address | None
) -> dict:
    lines = [_preview_line(item) for item in items]
    blockers = []
    if not user.name.strip():
        blockers.append(NAME_REQUIRED)
    if not profile.has_order_contact(user):
        blockers.append(EMAIL_REQUIRED if profile.order_contact() == "email" else PHONE_REQUIRED)
    if address is None:
        blockers.append(ADDRESS_REQUIRED)
    if not lines:
        blockers.append(CART_EMPTY)
    elif any(line["problem"] for line in lines):
        blockers.append(CART_PROBLEMS)
    return {
        "lines": [_public(line) for line in lines],
        **_totals(lines),
        "payment_mode": payment_mode(),
        # Which contact the checkout asks to prove: "phone", or "email" while
        # the live shop cannot send mobile codes (profile.order_contact).
        "contact_channel": profile.order_contact(),
        "address_id": address.id if address else None,
        "blockers": blockers,
        "ready": not blockers,
    }


def preview(db: Session, user: User, address_id: int | None = None, buy_now=None) -> dict:
    """
    What the review page shows: the lines at today's prices with anything wrong
    with them, the totals, how payment will work, and what still stands in the
    way (`blockers`). `ready` is true when nothing does. With `buy_now`, the one
    plant it names instead of the cart.
    """
    ensure_checkout_on()
    cancelling.expire_stale(db)
    address = _address_for(db, user, address_id)
    items = _buy_now_lines(db, buy_now) if buy_now else _cart_lines(db, _cart(db, user))
    return _build_preview(db, user, items, address)


# ---------------------------------------------------------------- placing


def find_repeat(db: Session, user: User, idempotency_key: str) -> Order | None:
    return db.scalar(
        select(Order).where(Order.user_id == user.id, Order.idempotency_key == idempotency_key)
    )


def _problem_lines(
    db: Session, user: User, items: list[CartItem] | list[Line], address: Address
) -> dict:
    fresh = _build_preview(db, user, items, address)
    return {
        "lines": [line for line in fresh["lines"] if line["problem"]],
        "preview": fresh,
    }


def place(
    db: Session,
    user: User,
    *,
    address_id: int,
    expected_total_minor: int,
    idempotency_key: str,
    note: str = "",
    buy_now=None,
) -> tuple[Order, bool]:
    """
    Place an order from the customer's cart, or with `buy_now` the one plant it
    names, leaving the cart as it was. Returns the order and whether it is new:
    the same idempotency key again returns the order it made the first time.

    Refusals, in the order they are checked:
      409 phone_required / email_required / not_ready_to_order   the account isn't ready (profile.ensure_can_order)
      404 address not found                     not theirs, or deleted
      404 plant_unavailable                     buy_now names a plant or size that has gone
      409 cart_empty
      409 cart_problems                         with the lines that can't be ordered as they are
      409 price_changed                         with the fresh preview, to confirm again
    """
    repeat = find_repeat(db, user, idempotency_key)
    if repeat is not None:
        return repeat, False

    ensure_checkout_on()
    mode = payment_mode()
    if mode not in BUILT_MODES:
        _refuse(
            "payments_unavailable",
            "Ordering here isn't available just now. Please order on WhatsApp.",
            http=status.HTTP_503_SERVICE_UNAVAILABLE,
        )

    cancelling.expire_stale(db)
    profile.ensure_can_order(db, user)
    address = addresses.get_own(db, user, address_id)

    if buy_now:
        # The cart isn't read, locked or emptied: it stays as it was.
        cart = None
        items = _buy_now_lines(db, buy_now)
    else:
        cart = _cart(db, user, lock=True)
        items = _cart_lines(db, cart)
    if not items:
        _refuse(CART_EMPTY, "Your cart is empty.")
    if any(line_problems(item.variant, item.quantity) for item in items):
        _refuse(
            CART_PROBLEMS,
            _cant_order(buy_now),
            **_problem_lines(db, user, items, address),
        )

    if len({item.variant.currency for item in items}) != 1:
        # Rupees and anything else can't be added up into one total.
        logger.error("A cart mixed currencies at checkout")
        _refuse(
            CART_PROBLEMS,
            "Some plants in your cart can't be ordered together. Please message us on WhatsApp.",
            **_problem_lines(db, user, items, address),
        )

    fresh = _build_preview(db, user, items, address)
    if fresh["total_minor"] != expected_total_minor:
        _refuse(
            PRICE_CHANGED,
            "Prices have changed since you reviewed your order. Check the new total and place it again.",
            preview=fresh,
        )

    now = _now()
    # Paid online (PayU, or the test provider): the order waits for its payment
    # and is placed once paid. "none": placed now, its payment due.
    awaiting = mode != "none"
    order = Order(
        number=numbering.allocate(db, now),
        user_id=user.id,
        status=s.AWAITING_PAYMENT if awaiting else s.PLACED,
        payment_status=s.PENDING if awaiting else s.DUE,
        payment_provider=mode,
        channel="web",
        currency=fresh["currency"],
        item_count=fresh["item_count"],
        subtotal_minor=fresh["subtotal_minor"],
        delivery_fee_minor=fresh["delivery_fee_minor"],
        total_minor=fresh["total_minor"],
        contact_name=user.name.strip(),
        # Their proved mobile, or else the delivery address's phone (while an
        # order can be placed with a verified email; profile.order_contact).
        contact_phone=user.phone_e164 if user.phone_verified_at and user.phone_e164 else address.recipient_phone,
        contact_email=user.email if user.email and user.email_verified_at else None,
        recipient_name=address.recipient_name,
        recipient_phone=address.recipient_phone,
        line1=address.line1,
        line2=address.line2,
        landmark=address.landmark,
        city=address.city,
        district=address.district,
        state=address.state,
        pincode=address.pincode,
        country=address.country,
        latitude=address.latitude,
        longitude=address.longitude,
        customer_note=(note or "").strip(),
        idempotency_key=idempotency_key,
        placed_at=now,
        created_at=now,
        updated_at=now,
    )
    db.add(order)
    db.flush()

    # Stock is taken size by size in id order (stock.give_back returns it the
    # same way), so two orders sharing sizes never wait on each other in a circle.
    taken_sizes = set()
    for item in sorted(items, key=lambda line: line.variant.id):
        variant = item.variant
        if variant.stock_quantity is None:
            continue
        if not stock.take(db, variant.id, item.quantity):
            # Someone else's order took the last ones a moment ago.
            db.rollback()
            db.expire_all()
            items = _buy_now_lines(db, buy_now) if buy_now else _cart_lines(db, _cart(db, user))
            _refuse(
                CART_PROBLEMS,
                _cant_order(buy_now),
                **_problem_lines(db, user, items, addresses.get_own(db, user, address_id)),
            )
        taken_sizes.add(variant.id)

    for item in items:
        variant = item.variant
        plant = variant.plant
        taken = variant.id in taken_sizes
        db.add(
            OrderItem(
                order_id=order.id,
                plant_id=plant.id,
                variant_id=variant.id,
                plant_slug=plant.slug,
                plant_name=plant.common_name,
                scientific_name=plant.scientific_name or "",
                variant_label=variant.label,
                sku=variant.sku,
                image_url=_image_url(plant),
                unit_price_minor=variant.price_minor,
                original_price_minor=variant.original_price_minor,
                quantity=item.quantity,
                line_total_minor=variant.price_minor * item.quantity,
                stock_taken=taken,
            )
        )

    db.flush()
    problem = money.totals_problem(db, order)
    if problem:
        # Can't happen: the lines and the totals come from the same preview. If
        # it ever does, no order is saved rather than one with a wrong total.
        logger.error("An order at checkout didn't add up (%s); nothing was saved", problem)
        db.rollback()
        _refuse(
            money.TOTAL_MISMATCH,
            "Something went wrong working out your total, so nothing was ordered or "
            "charged. Please try again, or message us on WhatsApp.",
            http=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    s.record(
        db,
        order,
        actor=s.CUSTOMER,
        from_status=None,
        note="Order placed. Waiting for payment." if awaiting else "Order placed.",
        now=now,
    )

    if cart is not None:
        db.execute(delete(CartItem).where(CartItem.cart_id == cart.id))
        cart.updated_at = now

    try:
        db.commit()
    except IntegrityError:
        # The same checkout, sent twice at the same moment: the other one won.
        db.rollback()
        repeat = find_repeat(db, user, idempotency_key)
        if repeat is None:
            raise
        return repeat, False

    db.refresh(order)
    if order.status == s.PLACED:
        emails.send_order_received(db, order)
    return order, True
