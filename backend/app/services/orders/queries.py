"""
Finding orders: one customer's own, and the dashboard's list, search and counts.

Lists are newest first and paged with a cursor (the last row's placed_at and id),
not an offset, so a page never repeats or skips an order when new ones arrive
while someone is scrolling. Reading orders also cancels any that waited too long
for their payment (cancelling.expire_stale), so nobody is shown a stale one.
"""

import base64
import binascii
import re
from datetime import datetime
from typing import NoReturn

from fastapi import HTTPException, status
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.models.customer import User
from app.models.order import Order
from app.services.orders import cancelling, views
from app.services.orders import statuses as s

DEFAULT_LIMIT = 20
MAX_LIMIT = 100


def _not_found() -> NoReturn:
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found")


def encode_cursor(order: Order) -> str:
    raw = f"{order.placed_at.isoformat()}|{order.id}".encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode_cursor(cursor: str) -> tuple[datetime, int]:
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        placed, order_id = base64.urlsafe_b64decode(padded.encode()).decode().split("|")
        return datetime.fromisoformat(placed), int(order_id)
    except (ValueError, binascii.Error, UnicodeDecodeError):
        raise HTTPException(
            status_code=422, detail="That page of orders has expired. Start again from the top."
        ) from None


def _page(db: Session, query, cursor: str | None, limit: int) -> tuple[list[Order], str | None]:
    limit = max(1, min(limit, MAX_LIMIT))
    if cursor:
        placed, order_id = decode_cursor(cursor)
        query = query.where(
            or_(Order.placed_at < placed, and_(Order.placed_at == placed, Order.id < order_id))
        )
    rows = list(db.scalars(query.order_by(Order.placed_at.desc(), Order.id.desc()).limit(limit + 1)))
    more = len(rows) > limit
    rows = rows[:limit]
    return rows, encode_cursor(rows[-1]) if more else None


# ---------------------------------------------------------------- the customer's own


def own(db: Session, user: User, public_id: str) -> Order:
    """One of this customer's orders. Anyone else's is "not found", not "forbidden"."""
    order = db.scalar(
        select(Order).where(Order.public_id == public_id, Order.user_id == user.id)
    )
    if order is None:
        _not_found()
    return order


def list_own(db: Session, user: User, cursor: str | None, limit: int = DEFAULT_LIMIT) -> dict:
    cancelling.expire_stale(db)
    orders, next_cursor = _page(db, select(Order).where(Order.user_id == user.id), cursor, limit)
    firsts = views.first_items(db, [order.id for order in orders])
    return {
        "items": [views.customer_summary(order, firsts.get(order.id)) for order in orders],
        "next_cursor": next_cursor,
    }


# ---------------------------------------------------------------- the dashboard


def by_public_id(db: Session, public_id: str) -> Order:
    order = db.scalar(select(Order).where(Order.public_id == public_id))
    if order is None:
        _not_found()
    return order


def _search(query, q: str):
    """The order number, the customer's or recipient's name, or their phone."""
    q = q.strip()
    if not q:
        return query
    matches = [
        Order.number.icontains(q, autoescape=True),
        Order.contact_name.icontains(q, autoescape=True),
        Order.recipient_name.icontains(q, autoescape=True),
    ]
    digits = re.sub(r"\D", "", q)
    if len(digits) >= 3:
        # "98765 43210", "+91 98765-43210" and "43210" all find +919876543210.
        digits = digits[-10:] if len(digits) > 10 else digits
        matches.append(Order.contact_phone.contains(digits, autoescape=True))
        matches.append(Order.recipient_phone.contains(digits, autoescape=True))
    return query.where(or_(*matches))


def list_all(
    db: Session,
    *,
    status_filter: str | None = None,
    q: str = "",
    cursor: str | None = None,
    limit: int = DEFAULT_LIMIT,
) -> dict:
    if status_filter and status_filter not in s.STATUSES:
        raise HTTPException(
            status_code=422, detail=f"Choose a status from: {', '.join(s.STATUSES)}."
        )
    cancelling.expire_stale(db)
    query = select(Order)
    if status_filter:
        query = query.where(Order.status == status_filter)
    query = _search(query, q or "")
    orders, next_cursor = _page(db, query, cursor, limit)
    firsts = views.first_items(db, [order.id for order in orders])
    return {
        "items": [views.admin_summary(order, firsts.get(order.id)) for order in orders],
        "next_cursor": next_cursor,
    }


def summary(db: Session) -> dict:
    """How many orders are in each status, for the dashboard's tabs and badges."""
    cancelling.expire_stale(db)
    counts = dict.fromkeys(s.STATUSES, 0)
    for order_status, number in db.execute(
        select(Order.status, func.count()).group_by(Order.status)
    ):
        counts[order_status] = number
    payment_due = db.scalar(
        select(func.count())
        .select_from(Order)
        .where(Order.payment_status == s.DUE, Order.status != s.CANCELLED)
    )
    return {"counts": counts, "total": sum(counts.values()), "payment_due": payment_due}
