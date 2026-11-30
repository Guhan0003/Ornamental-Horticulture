"""
The signed-in customer's cart, under /api/v1/account/cart.

Every answer is the whole cart at today's prices, so the cart page never has to
ask twice. The rules are in app/services/cart.py.
"""

from fastapi import APIRouter

from app.api.deps import CurrentCustomer, DbSession
from app.api.v1.endpoints.account.private import PrivateRoute
from app.schemas.cart import CartMerge, CartMergeRead, CartQuantity, CartRead
from app.services import cart

router = APIRouter(route_class=PrivateRoute)


@router.get("", response_model=CartRead)
def read_cart(db: DbSession, user: CurrentCustomer):
    """
    Their cart with today's price and stock for every line, what is wrong with
    each, and whether it is ready for checkout.
    """
    return cart.read(db, user)


@router.delete("", response_model=CartRead)
def clear_cart(db: DbSession, user: CurrentCustomer):
    """Empty it."""
    return cart.clear(db, user)


@router.put("/items/{variant_id}", response_model=CartRead)
def set_quantity(variant_id: int, data: CartQuantity, db: DbSession, user: CurrentCustomer):
    """
    Have this many of a size: 1–9, or 0 to take it out. Adds the line if it is
    new, up to 15 plants. A sold-out size is refused (409). When the shop counts
    its stock, a larger number is brought down to what it has, and `notices` says so.
    """
    return cart.set_quantity(db, user, variant_id, data.quantity)


@router.delete("/items/{variant_id}", response_model=CartRead)
def remove_item(variant_id: int, db: DbSession, user: CurrentCustomer):
    """Take a size out. Already gone is not an error."""
    return cart.remove(db, user, variant_id)


@router.post("/merge", response_model=CartMergeRead)
def merge_list(data: CartMerge, db: DbSession, user: CurrentCustomer):
    """
    Add the phone's list to the cart, at sign-in: `{items: [{slug, variant_id?,
    quantity}]}`, at most 30.

    Quantities are added to what is already in the cart, so this is NOT safe to
    call twice with the same list: the phone must clear its own list as soon as
    a merge succeeds. Anything that could not be added is listed in `skipped`.
    """
    return cart.merge(db, user, data.items)
