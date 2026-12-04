"""
Finding orders: one customer's own, and the dashboard's list, search and counts.

Lists are newest first and paged with a cursor (the last row's placed_at and id),
not an offset, so a page never repeats or skips an order when new ones arrive
while someone is scrolling. Reading orders also cancels any that waited too long
for their payment (cancelling.expire_stale), so nobody is shown a stale one.

The Orders screen reads the list a day at a time, a day in India (IST, UTC+05:30
all year, no summer time), and only the orders on its board: not one still
awaiting payment, nor one cancelled before it was ever paid for (on_board).
Those stay findable by status and search.
"""

import base64
import binascii
import re
from datetime import date, datetime, time, timedelta, timezone
from typing import NoReturn

from fastapi import HTTPException, status
from sqlalchemy import and_, func, not_, or_, select
from sqlalchemy.orm import Session

from app.models.customer import User
from app.models.order import Order, OrderItem
from app.services.orders import cancelling, numbering, seen, views
from app.services.orders import statuses as s

DEFAULT_LIMIT = 20
MAX_LIMIT = 100
DEFAULT_DAYS = 14
MAX_DAYS = 90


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
        "items": [
            views.customer_eyes(views.customer_summary(order, firsts.get(order.id))) for order in orders
        ],
        "next_cursor": next_cursor,
    }


# ---------------------------------------------------------------- the dashboard


def by_public_id(db: Session, public_id: str) -> Order:
    order = db.scalar(select(Order).where(Order.public_id == public_id))
    if order is None:
        _not_found()
    return order


def ist_today(now: datetime | None = None) -> date:
    """Today's date in India."""
    return (now or datetime.now(timezone.utc)).astimezone(numbering.IST).date()


def ist_bounds(day: date) -> tuple[datetime, datetime]:
    """The UTC moments an India day starts and ends (the end is the next day's start)."""
    start = datetime.combine(day, time(0, 0), tzinfo=numbering.IST).astimezone(timezone.utc)
    return start, start + timedelta(days=1)


def on_board():
    """
    The WHERE for orders the Orders screen shows: placed at some point. Not one
    awaiting payment, nor one cancelled while its payment was still pending or
    had failed (it was never placed).
    """
    return and_(
        Order.status != s.AWAITING_PAYMENT,
        not_(and_(Order.status == s.CANCELLED, Order.payment_status.in_((s.PENDING, s.FAILED)))),
    )


def _search(query, q: str):
    """
    Anything the shop might remember an order by: its number (with or without the
    dashes, "261203 0001" too) or its id from a link, who ordered it or who it goes
    to (name, phone, email), or a plant in it ("lily").
    """
    q = q.strip()
    if not q:
        return query
    matches = [
        Order.number.icontains(q, autoescape=True),
        Order.public_id == q,
        Order.contact_name.icontains(q, autoescape=True),
        Order.recipient_name.icontains(q, autoescape=True),
        Order.contact_email.icontains(q, autoescape=True),
        Order.id.in_(
            select(OrderItem.order_id).where(
                or_(
                    OrderItem.plant_name.icontains(q, autoescape=True),
                    OrderItem.scientific_name.icontains(q, autoescape=True),
                )
            )
        ),
    ]
    # The number typed without its dashes, or with spaces: "SW 261203 0001".
    compact = re.sub(r"[\s-]", "", q)
    if len(compact) >= 4 and re.search(r"\d", compact):
        matches.append(func.replace(Order.number, "-", "").icontains(compact, autoescape=True))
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
    day: date | None = None,
    unseen: bool = False,
    board: bool = False,
) -> dict:
    """
    The shop's list, newest first. Each filter narrows it: one status, a search,
    one India day, unseen orders only, the board's orders only.
    """
    if status_filter and status_filter not in s.STATUSES:
        raise HTTPException(
            status_code=422, detail=f"Choose a status from: {', '.join(s.STATUSES)}."
        )
    cancelling.expire_stale(db)
    query = select(Order)
    if status_filter:
        query = query.where(Order.status == status_filter)
    if day:
        start, end = ist_bounds(day)
        query = query.where(Order.placed_at >= start, Order.placed_at < end)
    if unseen:
        query = query.where(seen.unseen_clause())
    if board:
        query = query.where(on_board())
    query = _search(query, q or "")
    orders, next_cursor = _page(db, query, cursor, limit)
    return {"items": views.admin_rows(db, orders), "next_cursor": next_cursor}


def days(db: Session, *, before: date | None = None, limit: int = DEFAULT_DAYS) -> list[dict]:
    """
    The India days before `before` (today when left out) that have orders on the
    board, newest first, with how many: the Orders screen's "2 Dec · 4 orders".
    Pass the last day back as `before` for more.

    The day is read from the order number (SW-YYMMDD-NNNN), which numbering.py
    builds from the India date of the very moment that becomes placed_at, so it
    groups the same on SQLite and Postgres with no time-zone SQL.
    """
    cancelling.expire_stale(db)
    limit = max(1, min(limit, MAX_DAYS))
    start, _ = ist_bounds(before or ist_today())
    number_day = func.substr(Order.number, len(numbering.PREFIX) + 2, 6)
    rows = db.execute(
        select(number_day, func.count())
        .where(Order.placed_at < start, on_board())
        .group_by(number_day)
        .order_by(number_day.desc())
        .limit(limit)
    ).all()
    return [
        {"day": datetime.strptime(yymmdd, "%y%m%d").date(), "count": count}
        for yymmdd, count in rows
    ]


def summary(db: Session) -> dict:
    """
    How many orders are in each status, for the dashboard's tabs and badges; how
    many the shop hasn't noted yet (the bar's "Orders 3"); and how many were
    started today in India and are still awaiting payment ("2 started, not paid").
    """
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
    unseen = db.scalar(select(func.count()).select_from(Order).where(seen.unseen_clause()))
    start, end = ist_bounds(ist_today())
    awaiting_today = db.scalar(
        select(func.count())
        .select_from(Order)
        .where(
            Order.status == s.AWAITING_PAYMENT, Order.placed_at >= start, Order.placed_at < end
        )
    )
    return {
        "counts": counts,
        "total": sum(counts.values()),
        "payment_due": payment_due,
        "unseen": unseen,
        "awaiting_today": awaiting_today,
    }
