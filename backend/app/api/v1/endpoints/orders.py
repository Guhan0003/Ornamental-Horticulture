"""
The shop's orders, under /api/v1/orders. Every route needs the admin login.

    GET  /orders?status=&q=&day=&unseen=&board=&cursor=&limit=
                                             newest first; q is a number, name or phone,
                                             day an India date (YYYY-MM-DD)
    GET  /orders/summary                     how many in each status, and unseen
    GET  /orders/days?before=&limit=         earlier India days with orders, and how many
    GET  /orders/picklist                    every plant still to pack, added up
    GET  /orders/{public_id}                 everything, timeline and payments too
    POST /orders/{public_id}/seen            the shop opened it (idempotent)
    POST /orders/{public_id}/status          {to, note?, reason?}
    POST /orders/{public_id}/payment         {status: "paid", note?}

Answers are private (no-store), like the customer's own: they hold addresses.
"""

from datetime import date

from fastapi import APIRouter, Depends, Query

from app.api.deps import DbSession, get_current_admin
from app.api.v1.endpoints.account.private import PrivateRoute
from app.schemas.order import (
    AdminOrderList,
    AdminOrderRead,
    MarkPaid,
    OrderCounts,
    OrderDay,
    OrderStatus,
    PickList,
    StatusChange,
)
from app.services.orders import cancelling, dashboard, payments, picking, queries, seen, views

router = APIRouter(route_class=PrivateRoute, dependencies=[Depends(get_current_admin)])


@router.get("", response_model=AdminOrderList)
def list_orders(
    db: DbSession,
    status: OrderStatus | None = None,
    q: str = Query(default="", max_length=100),
    cursor: str | None = None,
    limit: int = Query(default=queries.DEFAULT_LIMIT, ge=1, le=queries.MAX_LIMIT),
    day: date | None = None,
    unseen: bool = False,
    board: bool = False,
):
    """
    Newest first, in one status or all. Pass `next_cursor` back as `cursor` for more.

    For the Orders screen: `day` keeps one day in India; `unseen` only orders the
    shop hasn't opened; `board` leaves out orders still awaiting payment and
    ones cancelled before they were paid for.
    """
    return queries.list_all(
        db,
        status_filter=status,
        q=q,
        cursor=cursor,
        limit=limit,
        day=day,
        unseen=unseen,
        board=board,
    )


@router.get("/summary", response_model=OrderCounts)
def order_counts(db: DbSession):
    """How many orders in each status, and how many still to collect payment for."""
    return queries.summary(db)


@router.get("/days", response_model=list[OrderDay])
def order_days(
    db: DbSession,
    before: date | None = None,
    limit: int = Query(default=queries.DEFAULT_DAYS, ge=1, le=queries.MAX_DAYS),
):
    """
    The India days before `before` (today when left out) with orders on the
    board, newest first, and how many each. Pass the last day back for more.
    """
    return queries.days(db, before=before, limit=limit)


@router.get("/picklist", response_model=PickList)
def pick_list(db: DbSession):
    """
    The plants to get ready: those in orders paid and not yet sent to the hub,
    any day, without a refund due. Grouped by plant and size, most first.
    """
    return picking.pick_list(db)


def _order(db, public_id: str):
    cancelling.expire_stale(db)
    return queries.by_public_id(db, public_id)


@router.get("/{public_id}", response_model=AdminOrderRead)
def read_order(public_id: str, db: DbSession):
    return views.for_admin(db, _order(db, public_id))


@router.post("/{public_id}/seen", response_model=AdminOrderRead)
def mark_seen(public_id: str, db: DbSession):
    """The shop opened the order. Sent again, nothing changes: the first time is kept."""
    return views.for_admin(db, seen.mark(db, _order(db, public_id)))


@router.post("/{public_id}/status", response_model=AdminOrderRead)
def change_status(public_id: str, data: StatusChange, db: DbSession):
    """
    Move it forward (placed -> confirmed -> packed -> shipped -> delivered; a step
    may be skipped) or cancel it before delivery, with a reason (422
    reason_required without one). Anything else is 409 bad_transition.
    """
    order = dashboard.change_status(db, _order(db, public_id), data.to, data.note, data.reason)
    return views.for_admin(db, order)


@router.post("/{public_id}/payment", response_model=AdminOrderRead)
def mark_paid(public_id: str, data: MarkPaid, db: DbSession):
    """The money was collected (cash or UPI). Only for an order whose payment is due (409 not_due)."""
    order = payments.mark_paid(db, _order(db, public_id), data.note)
    return views.for_admin(db, order)
