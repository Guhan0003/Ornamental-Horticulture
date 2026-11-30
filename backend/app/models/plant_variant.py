from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.plant import Plant


def _now() -> datetime:
    return datetime.now(timezone.utc)


class PlantVariant(Base):
    """
    One size a plant is sold in: "6-inch pot", "with white decor pot".

    Every plant has exactly one default variant, and that one mirrors the plant's
    own price columns (app/services/variants.py keeps them in step both ways). The
    plant page and the baked catalogue still read the plant's columns, so a plant
    with only its default looks exactly as it did before sizes existed. The cart
    and, later, checkout read the variant: it is what a customer actually buys.

    `stock_quantity` is null when the shop does not count this size (most plants),
    and a number when it does (a one-of-one rare plant). Zero counted means sold
    out, whatever `availability` says.
    """

    __tablename__ = "plant_variants"
    __table_args__ = (
        # At most one default per plant, held by the database itself so that two
        # saves racing each other cannot both win. Partial, so the other sizes of
        # a plant (is_default false) are not constrained at all.
        Index(
            "uq_plant_variants_one_default",
            "plant_id",
            unique=True,
            postgresql_where=text("is_default"),
            sqlite_where=text("is_default"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    plant_id: Mapped[int] = mapped_column(
        ForeignKey("plants.id", ondelete="CASCADE"), index=True
    )
    # Empty for the default of a plant sold in one size: it is just "the plant".
    label: Mapped[str] = mapped_column(String(80), default="")
    # The shop's own code for it, if it keeps one. Unique across the shop.
    sku: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True)

    # Paise, as on Plant. Null means "price on request".
    price_minor: Mapped[int | None] = mapped_column(Integer, nullable=True)
    original_price_minor: Mapped[int | None] = mapped_column(Integer, nullable=True)
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    price_note: Mapped[str] = mapped_column(String(120), default="")
    # in_stock / ask / sold_out, as on Plant.
    availability: Mapped[str] = mapped_column(String(20), default="in_stock")
    # Null: not counted. A number: how many the shop has.
    stock_quantity: Mapped[int | None] = mapped_column(Integer, nullable=True)

    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, onupdate=_now
    )

    # One way only: a plant row knows nothing of its variants, so nothing that
    # loads or serialises a plant changes. Deleting a plant takes its variants
    # with it in the database (ON DELETE CASCADE), not in the ORM.
    plant: Mapped[Plant] = relationship(lazy="raise_on_sql")
