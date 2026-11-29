"""
A customer's saved delivery addresses.

Soft-deleted rather than removed, because an order will remember which address
it was placed against. Whenever someone has any live address, exactly one of
them is the default, so checkout always has one to offer without asking.
"""

from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.models.customer import Address, User
from app.schemas.address import AddressCreate, AddressUpdate
from app.services.accounts import pincode

# Enough for home, work, parents and a few gifts; a limit so one account can't
# fill the table.
MAX_ADDRESSES = 10

# Columns a PATCH may leave out but never set to null.
_NULLABLE = {"latitude", "longitude"}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _live(user: User):
    return select(Address).where(Address.user_id == user.id, Address.deleted_at.is_(None))


def to_read(address: Address) -> dict:
    """The address as the API returns it, with its delivery window."""
    data = {column.name: getattr(address, column.name) for column in Address.__table__.columns}
    data["delivery"] = pincode.delivery_for_state(address.state)
    return data


def list_live(db: Session, user: User) -> list[Address]:
    """The default first, then the newest."""
    return list(
        db.scalars(
            _live(user).order_by(
                Address.is_default.desc(), Address.created_at.desc(), Address.id.desc()
            )
        )
    )


def count_live(db: Session, user: User) -> int:
    return db.scalar(
        select(func.count())
        .select_from(Address)
        .where(Address.user_id == user.id, Address.deleted_at.is_(None))
    )


def get_own(db: Session, user: User, address_id: int) -> Address:
    """
    One of this customer's live addresses. Anyone else's is "not found", not
    "forbidden", so the answer says nothing about which ids exist.
    """
    address = db.scalar(_live(user).where(Address.id == address_id))
    if address is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Address not found")
    return address


def create(db: Session, user: User, data: AddressCreate) -> Address:
    count = count_live(db, user)
    if count >= MAX_ADDRESSES:
        raise HTTPException(
            status_code=422,
            detail=f"You can keep up to {MAX_ADDRESSES} addresses. "
            "Delete one to add another.",
        )
    address = Address(user_id=user.id, is_default=count == 0, **data.model_dump())
    db.add(address)
    db.commit()
    db.refresh(address)
    return address


def edit(db: Session, user: User, address_id: int, data: AddressUpdate) -> Address:
    address = get_own(db, user, address_id)
    for field, value in data.model_dump(exclude_unset=True).items():
        if value is None and field not in _NULLABLE:
            continue
        setattr(address, field, value)
    db.commit()
    db.refresh(address)
    return address


def _make_default(db: Session, user: User, address: Address) -> None:
    db.execute(
        update(Address)
        .where(Address.user_id == user.id, Address.id != address.id)
        .values(is_default=False)
    )
    address.is_default = True


def set_default(db: Session, user: User, address_id: int) -> Address:
    address = get_own(db, user, address_id)
    _make_default(db, user, address)
    db.commit()
    db.refresh(address)
    return address


def soft_delete(db: Session, user: User, address_id: int) -> None:
    """Remove it from the list. If it was the default, the newest other one takes over."""
    address = get_own(db, user, address_id)
    was_default = address.is_default
    address.deleted_at = _now()
    address.is_default = False
    db.flush()

    if was_default:
        successor = db.scalar(
            _live(user).order_by(Address.created_at.desc(), Address.id.desc()).limit(1)
        )
        if successor is not None:
            _make_default(db, user, successor)
    db.commit()
