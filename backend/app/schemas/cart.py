from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

# What can be wrong with a cart line. Each one keeps the line out of checkout;
# the first two also keep it out of the subtotal.
#   sold_out          none left (or the shop marked it sold out)
#   price_on_request  no price set: the shop has to be asked
#   limited_stock     fewer left than the line asks for; `available` says how many
ProblemCode = Literal["sold_out", "price_on_request", "limited_stock"]

# Something this request changed that the customer did not ask for.
#   quantity_capped   brought down to what is in stock, or to the most per plant
NoticeCode = Literal["quantity_capped"]

# Why a plant from the phone's list did not make it into the cart.
#   not_found        no plant at that address (taken off the site, or mistyped)
#   size_not_found   the plant no longer has the size the phone remembered
#   cart_full        the cart already holds as many plants as it can
SkipReason = Literal["not_found", "size_not_found", "cart_full"]


class CartImage(BaseModel):
    """Enough of the cover to draw a thumbnail, without its inline preview."""

    url: str
    alt: str = ""
    background: str = ""


class CartPlant(BaseModel):
    slug: str
    common_name: str
    image: CartImage


class CartVariant(BaseModel):
    label: str
    is_default: bool
    price_note: str


class LineProblem(BaseModel):
    code: ProblemCode
    message: str
    # For limited_stock: how many the shop has.
    available: int | None = None


class CartProblem(LineProblem):
    """A line's problem, repeated at the top of the cart with the line it is on."""

    variant_id: int


class CartNotice(BaseModel):
    code: NoticeCode
    variant_id: int
    quantity: int
    message: str


class CartLine(BaseModel):
    variant_id: int
    plant: CartPlant
    variant: CartVariant
    # Today's price, read from the size every time. Null: price on request.
    unit_price_minor: int | None
    original_price_minor: int | None
    currency: str
    quantity: int
    # Null when the line has no price, and so adds nothing to the subtotal.
    line_total_minor: int | None
    availability: str
    stock_quantity: int | None
    added_at: datetime
    problems: list[LineProblem]


class CartRead(BaseModel):
    lines: list[CartLine]
    # Lines that are priced and not sold out, at today's prices.
    subtotal_minor: int
    currency: str
    # Pieces in lines that are not sold out, as My list counts them.
    item_count: int
    # At least one line, and nothing wrong with any of them.
    checkout_ready: bool
    problems: list[CartProblem]
    notices: list[CartNotice] = Field(default_factory=list)


class CartQuantity(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Checked in app/services/cart.py, so that a wrong number gets a sentence a
    # customer can read rather than a validation error.
    quantity: int


class MergeItem(BaseModel):
    """One entry from the phone's list. Its storage is the customer's to edit."""

    slug: str = Field(max_length=160)
    variant_id: int | None = None
    # Brought into 1–9 rather than refused, as the phone's own list does.
    quantity: int = 1


class CartMerge(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Twice what a list can hold, so an old phone with a longer list is not
    # refused outright; whatever does not fit is reported in `skipped`.
    items: list[MergeItem] = Field(max_length=30)


class SkippedItem(BaseModel):
    slug: str
    reason: SkipReason


class CartMergeRead(CartRead):
    skipped: list[SkippedItem]


class WishlistItemRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    slug: str
    common_name: str
    image: CartImage
    price_minor: int | None
    original_price_minor: int | None
    currency: str
    price_note: str
    availability: str
    added_at: datetime


# Why a plant saved on the phone did not make it onto the account's list.
#   not_found   no plant at that address (taken off the site, or mistyped)
#   list_full   the list already holds as many plants as it can
SavedSkipReason = Literal["not_found", "list_full"]


class WishlistMerge(BaseModel):
    """The plants a phone saved before signing in, newest first."""

    model_config = ConfigDict(extra="forbid")

    # As many as a list can hold; the phone keeps no more than that.
    slugs: list[Annotated[str, Field(max_length=160)]] = Field(max_length=100)


class SkippedSaved(BaseModel):
    slug: str
    reason: SavedSkipReason


class WishlistMergeRead(BaseModel):
    # The whole list afterwards, newest first, as GET /wishlist gives it.
    items: list[WishlistItemRead]
    skipped: list[SkippedSaved]
