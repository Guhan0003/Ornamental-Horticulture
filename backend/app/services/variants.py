"""
The sizes a plant is sold in, and keeping the default one in step with the plant.

Two things read a plant's price. The plant page and the baked catalogue read the
plant's own columns, exactly as they did before sizes existed; the cart (and
later checkout) reads the variant, because that is what a customer buys. The
default variant is where the two meet, and this module keeps them equal both
ways:

- a plant saved through the plant form copies its price columns onto its
  default variant (`sync_default_from_plant`);
- a list of sizes saved through the variants API copies the default's price
  columns back onto the plant (`replace_variants`), so the page shows them.

Both run inside the caller's transaction, so a plant and its default can never
be committed out of step.
"""

from typing import NoReturn

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.plant import Plant
from app.models.plant_variant import PlantVariant
from app.schemas.variant import VariantWrite

# The plant columns a default variant mirrors. Currency is the plant's for every
# size: one plant is never priced in two currencies.
MIRRORED = ("price_minor", "original_price_minor", "currency", "price_note", "availability")


def effective_availability(variant: PlantVariant) -> str:
    """What a shopper can do: a size that is counted and has none left is sold out."""
    if variant.stock_quantity is not None and variant.stock_quantity <= 0:
        return "sold_out"
    return variant.availability


def for_plant(db: Session, plant_id: int) -> list[PlantVariant]:
    """A plant's sizes in the order a shopper sees them."""
    return list(
        db.scalars(
            select(PlantVariant)
            .where(PlantVariant.plant_id == plant_id)
            .order_by(PlantVariant.sort_order, PlantVariant.id)
        )
    )


def default_for(db: Session, plant_id: int) -> PlantVariant | None:
    return db.scalar(
        select(PlantVariant).where(
            PlantVariant.plant_id == plant_id, PlantVariant.is_default.is_(True)
        )
    )


def sync_default_from_plant(db: Session, plant: Plant) -> PlantVariant:
    """
    Copy the plant's price columns onto its default variant, making the default
    if it has none (a plant just created). Flushes, so a new plant gets its id;
    the caller commits.

    Only the mirrored columns are touched. The default's label, SKU, stock count
    and place in the list belong to the variants API, and the plant form, which
    has no such fields, never overwrites them.
    """
    db.flush()
    variant = default_for(db, plant.id)
    if variant is None:
        variant = PlantVariant(plant_id=plant.id, is_default=True, label="", sort_order=0)
        db.add(variant)
    for field in MIRRORED:
        setattr(variant, field, getattr(plant, field))
    db.flush()
    return variant


# ---------------------------------------------------------------- replacing the list


def _refuse(detail: str, code: int = 422) -> NoReturn:
    raise HTTPException(status_code=code, detail=detail)


def _check(
    db: Session, plant: Plant, wanted: list[VariantWrite], existing: dict[int, PlantVariant]
) -> None:
    """Everything that can be wrong with a list of sizes, before anything is written."""
    if sum(1 for variant in wanted if variant.is_default) != 1:
        _refuse("Choose exactly one size as the default.")

    ids = [variant.id for variant in wanted if variant.id is not None]
    if len(ids) != len(set(ids)):
        _refuse("The same size is in the list twice.")
    if any(variant_id not in existing for variant_id in ids):
        _refuse("One of these sizes no longer exists. Reload the page and try again.")

    if len(wanted) > 1 and any(not variant.label for variant in wanted):
        _refuse('Give each size a name, such as "6-inch pot", when there is more than one.')
    labels = [variant.label.casefold() for variant in wanted]
    if len(labels) != len(set(labels)):
        _refuse("Two sizes have the same name. Give each size its own.")

    skus = [variant.sku for variant in wanted if variant.sku]
    if len(skus) != len(set(skus)):
        _refuse("Two sizes have the same SKU.")
    if skus:
        taken = db.scalar(
            select(PlantVariant.sku).where(
                PlantVariant.sku.in_(skus), PlantVariant.plant_id != plant.id
            )
        )
        if taken:
            _refuse(f"The SKU {taken} is already used by another plant.", status.HTTP_409_CONFLICT)


def _mirror_default_onto_plant(plant: Plant, default: PlantVariant) -> None:
    plant.price_minor = default.price_minor
    plant.original_price_minor = default.original_price_minor
    plant.price_note = default.price_note
    # The page says sold out when the default size has none left.
    plant.availability = effective_availability(default)


def replace_variants(db: Session, plant: Plant, wanted: list[VariantWrite]) -> bool:
    """
    Make the plant's sizes exactly `wanted`, in that order, and commit.

    A size sent with its id is kept and edited, so the carts it is in keep it. A
    size sent without one is new. A size left out is deleted, and its cart lines
    go with it (ON DELETE CASCADE). The default's prices are copied onto the
    plant. Returns whether the plant itself changed, which is when the baked
    catalogue needs rebuilding.
    """
    existing = {variant.id: variant for variant in for_plant(db, plant.id)}
    _check(db, plant, wanted, existing)

    # Two passes, because the database checks its unique indexes row by row: a
    # default moving from one size to another, or two sizes swapping SKUs, would
    # otherwise clash half-way through. First clear both on every size that stays
    # and remove the ones that go...
    kept = {variant.id for variant in wanted if variant.id is not None}
    for variant_id, variant in existing.items():
        if variant_id in kept:
            variant.is_default = False
            variant.sku = None
        else:
            db.delete(variant)
    db.flush()

    # ...then write every size as it should be.
    default = None
    for position, item in enumerate(wanted):
        variant = existing[item.id] if item.id is not None else PlantVariant(plant_id=plant.id)
        if item.id is None:
            db.add(variant)
        for field, value in item.model_dump(exclude={"id"}).items():
            setattr(variant, field, value)
        variant.currency = plant.currency
        variant.sort_order = position
        if item.is_default:
            default = variant
    db.flush()

    _mirror_default_onto_plant(plant, default)
    plant_changed = db.is_modified(plant)
    db.commit()
    return plant_changed


def to_read(variant: PlantVariant) -> dict:
    """The size as the API returns it, with what a shopper can do now."""
    data = {column.name: getattr(variant, column.name) for column in PlantVariant.__table__.columns}
    data["availability"] = effective_availability(variant)
    return data
