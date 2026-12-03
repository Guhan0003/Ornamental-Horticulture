"""
What the shop does to an order from the dashboard: move it along, or cancel it.
Marking an order paid by hand is payments.mark_paid. Either also marks the
order seen (seen.py): the shop can't act on an order without having seen it.
"""

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.order import Order
from app.services.orders import cancelling, seen
from app.services.orders import statuses as s

BAD_TRANSITION = "bad_transition"
REASON_REQUIRED = "reason_required"


def change_status(db: Session, order: Order, to: str, note: str = "", reason: str = "") -> Order:
    """
    Forward moves (placed -> confirmed -> packed -> shipped -> delivered, a step
    may be skipped) and cancelling before delivery, with a reason. Anything else
    is a 409 bad_transition.
    """
    order = s.lock(db, order.id)
    if not s.allowed(order.status, to, s.ADMIN):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": BAD_TRANSITION,
                "message": f"An order that is {order.status.replace('_', ' ')} can't be "
                f"marked {to.replace('_', ' ')}.",
                "from": order.status,
                "to": to,
            },
        )
    if to == s.CANCELLED:
        reason = (reason or note or "").strip()
        if not reason:
            raise HTTPException(
                status_code=422,
                detail={"code": REASON_REQUIRED, "message": "Give a reason for cancelling."},
            )
        cancelling.cancel(db, order, actor=s.ADMIN, reason=reason)
    else:
        s.move(db, order, to, actor=s.ADMIN, note=(note or "").strip())
    seen.note(order)
    db.commit()
    return order
