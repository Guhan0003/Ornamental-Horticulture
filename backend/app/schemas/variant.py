from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.common import Text
from app.schemas.plant import Availability, PriceMinor, price_problem

# The most sizes one plant can be offered in. Pots come in a handful of sizes; a
# limit keeps one save from writing a table's worth of rows.
MAX_VARIANTS = 10

# How many of one size the shop can say it has. Far past any plant nursery's
# count, and comfortably inside a Postgres integer.
StockQuantity = Annotated[int, Field(ge=0, le=100_000)]


class VariantWrite(BaseModel):
    """
    One size in the admin's list. Send `id` to keep (and edit) a size that exists,
    so the carts it is in keep it; leave it out to add a new one.
    """

    model_config = ConfigDict(extra="forbid")

    id: int | None = None
    label: Text(80) = ""
    sku: Text(64) | None = None
    price_minor: PriceMinor | None = None
    original_price_minor: PriceMinor | None = None
    price_note: Text(120) = ""
    availability: Availability = "in_stock"
    # Null: not counted. 0: none left, so sold out.
    stock_quantity: StockQuantity | None = None
    is_default: bool = False

    @field_validator("sku")
    @classmethod
    def _empty_sku_is_none(cls, value: str | None) -> str | None:
        # An empty SKU is no SKU, so several sizes can all be without one and
        # the unique index never sees two "".
        return value or None

    @model_validator(mode="after")
    def _prices(self) -> "VariantWrite":
        problem = price_problem(self.price_minor, self.original_price_minor)
        if problem:
            raise ValueError(problem)
        return self


class VariantListWrite(BaseModel):
    """
    Every size of a plant, in the order a shopper should see them. Replaces the
    list in one go: a size left out is removed, and leaves every cart it was in.
    """

    model_config = ConfigDict(extra="forbid")

    variants: list[VariantWrite] = Field(min_length=1, max_length=MAX_VARIANTS)


class VariantRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    label: str
    sku: str | None
    price_minor: int | None
    original_price_minor: int | None
    currency: str
    price_note: str
    # What a shopper can do now: a counted size with none left reads sold_out.
    availability: str
    stock_quantity: int | None
    sort_order: int
    is_default: bool
