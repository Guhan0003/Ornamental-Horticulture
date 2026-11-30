"""
A signed-in customer's cart and wishlist (ACCOUNTS_AND_ORDERS.md §4, module 2).

A guest's cart lives on their phone, as My list does; these tables hold it once
they sign in. Neither stores a price: a cart always shows today's, read from the
variant each time (rule 3, "the server decides the price").

Everything here goes with its customer, and with the plant or size it points at
(ON DELETE CASCADE). A plant taken off the site simply leaves the carts and
wishlists it was in; there is nothing left to sell, so nothing is kept.
"""

from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, Integer, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.plant_variant import PlantVariant


def _now() -> datetime:
    return datetime.now(timezone.utc)


class Cart(Base):
    """One per customer, made the first time they put something in it."""

    __tablename__ = "carts"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), unique=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    # Moved on every change to the cart's lines, not only to this row, so it
    # says when the customer last touched their cart.
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, onupdate=_now
    )


class CartItem(Base):
    """One size of one plant in a cart, and how many."""

    __tablename__ = "cart_items"
    # One line per size: adding it again changes the quantity. Also the index
    # every read of a cart uses, since cart_id comes first.
    __table_args__ = (UniqueConstraint("cart_id", "variant_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    cart_id: Mapped[int] = mapped_column(ForeignKey("carts.id", ondelete="CASCADE"))
    # Indexed so deleting a size (and its plant) finds its cart lines quickly.
    variant_id: Mapped[int] = mapped_column(
        ForeignKey("plant_variants.id", ondelete="CASCADE"), index=True
    )
    quantity: Mapped[int] = mapped_column(Integer)
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    variant: Mapped[PlantVariant] = relationship(lazy="raise_on_sql")


class WishlistItem(Base):
    """
    A plant saved for later: "tell me when it's back". A plant, not a size,
    because what someone wants back is the plant.
    """

    __tablename__ = "wishlist_items"
    __table_args__ = (UniqueConstraint("user_id", "plant_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    # Indexed for the same reason as cart_items.variant_id.
    plant_id: Mapped[int] = mapped_column(
        ForeignKey("plants.id", ondelete="CASCADE"), index=True
    )
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
