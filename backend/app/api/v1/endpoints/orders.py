"""
The shop's orders, under /api/v1/orders. Every route needs the admin login.

    GET  /orders?status=&q=&day=&unseen=&board=&cursor=&limit=
                                             newest first; q is a number, name or phone,
                                             day an India date (YYYY-MM-DD)
    GET  /orders/summary                     how many in each status, and unseen
    GET  /orders/days?before=&limit=         earlier India days with orders, and how many
    GET  /orders/picklist                    every plant still to pack, added up
    GET  /orders/{public_id}                 everything, timeline and payments too
    GET  /orders/{public_id}/invoice         the customer's invoice, a PDF, once paid
    POST /orders/{public_id}/status          {to, from_status?, note?, reason?}
    POST /orders/bulk-status                 {moves: [{public_id, from_status, to}]}
    POST /orders/{public_id}/payment         {status: "paid", note?}
    POST /orders/{public_id}/refund          {amount_minor, reference, note?}

Answers are private (no-store), like the customer's own: they hold addresses.
"""

from datetime import date

from fastapi import APIRouter, Depends, Query, Response

from app.api.deps import DbSession, get_current_admin
from app.api.v1.endpoints.account.private import PrivateRoute
from app.schemas.order import (
    AdminOrderList,
    AdminOrderRead,
    BulkStatusChange,
    BulkStatusResult,
    MarkPaid,
    OrderCounts,
    OrderDay,
    OrderStatus,
    PickList,
    RefundCreate,
    StatusChange,
)
from app.services.orders import (
    cancelling,
    dashboard,
    invoice,
    payments,
    picking,
    queries,
    refunds,
    views,
)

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
    shop hasn't noted yet; `board` leaves out orders still awaiting payment and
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


@router.post("/bulk-status", response_model=BulkStatusResult)
def change_many(data: BulkStatusChange, db: DbSession):
    """
    Several orders one step forward each, from the Orders screen's Select. Each
    is moved or refused on its own (changed meanwhile, or not that next step);
    the answer lists both.
    """
    cancelling.expire_stale(db)
    return dashboard.change_many(db, [(m.public_id, m.from_status, m.to) for m in data.moves])


def _order(db, public_id: str):
    cancelling.expire_stale(db)
    return queries.by_public_id(db, public_id)


@router.get("/{public_id}", response_model=AdminOrderRead)
def read_order(public_id: str, db: DbSession):
    return views.for_admin(db, _order(db, public_id))


@router.get("/{public_id}/invoice", response_class=Response)
def download_invoice(public_id: str, db: DbSession):
    """The same invoice the customer downloads. 409 invoice_not_ready until paid."""
    return invoice.pdf_response(db, _order(db, public_id))


@router.post("/{public_id}/status", response_model=AdminOrderRead)
def change_status(public_id: str, data: StatusChange, db: DbSession):
    """
    Move it forward (placed -> confirmed -> packed -> shipped -> delivered; a step
    may be skipped) or cancel it before delivery, with a reason (422
    reason_required without one). Anything else is 409 bad_transition.
    """
    order = dashboard.change_status(
        db, _order(db, public_id), data.to, data.note, data.reason, from_status=data.from_status
    )
    return views.for_admin(db, order)


@router.post("/{public_id}/payment", response_model=AdminOrderRead)
def mark_paid(public_id: str, data: MarkPaid, db: DbSession):
    """The money was collected (cash or UPI). Only for an order whose payment is due (409 not_due)."""
    order = payments.mark_paid(db, _order(db, public_id), data.note)
    return views.for_admin(db, order)


@router.post("/{public_id}/refund", response_model=AdminOrderRead)
def record_refund(public_id: str, data: RefundCreate, db: DbSession):
    """
    Write down a refund the shop has already made in PayU (or by UPI). Nothing
    here moves money; this is the record that it moved, and it is what stops the
    order showing "Refund due".

    `reference` is PayU's refund id or the bank's UTR, and is required. A full
    refund sets the payment status to `refunded`; a partial one leaves it paid.

    409 not_paid (nothing arrived), refund_too_much (more than is left), or
    refund_already_recorded (that reference is already on this order).
    """
    order = _order(db, public_id)
    refunds.record(
        db,
        order,
        amount_minor=data.amount_minor,
        reference=data.reference,
        note=data.note,
    )
    return views.for_admin(db, order)
