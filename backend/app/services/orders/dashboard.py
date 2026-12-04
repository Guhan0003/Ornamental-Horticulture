"""
What the shop does to an order from the dashboard: move it along, or cancel it.
Marking an order paid by hand is payments.mark_paid.
"""

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.order import Order
from app.services.orders import cancelling
from app.services.orders import statuses as s

BAD_TRANSITION = "bad_transition"
ORDER_MOVED = "order_moved"
REASON_REQUIRED = "reason_required"


def _moved_meanwhile(order: Order, expected: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail={
            "code": ORDER_MOVED,
            "message": f"{order.number} was changed meanwhile: it is now "
            f"{order.status.replace('_', ' ')}. Nothing was done.",
            "from": order.status,
            "expected": expected,
        },
    )


def change_status(
    db: Session,
    order: Order,
    to: str,
    note: str = "",
    reason: str = "",
    from_status: str | None = None,
) -> Order:
    """
    Forward moves (placed -> confirmed -> packed -> shipped -> delivered, a step
    may be skipped), one step back to undo a press, and cancelling before
    delivery, with a reason. Anything else is a 409 bad_transition.

    `from_status` is what the shop's screen showed. When given and the order has
    moved since, nothing is done (409 order_moved): a stale "Noted" must never
    become a step back for an order someone else already moved on.
    """
    order = s.lock(db, order.id)
    if from_status is not None and order.status != from_status:
        raise _moved_meanwhile(order, from_status)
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
        note = (note or "").strip()
        if s.is_back(order.status, to) and not note:
            note = "Moved back a step."
        s.move(db, order, to, actor=s.ADMIN, note=note)
    db.commit()
    return order


def change_many(db: Session, moves: list[tuple[str, str, str]]) -> dict:
    """
    Several orders, each one step forward: `moves` is (public_id, from_status, to)
    as the screen showed them. Each is checked and moved on its own, so one that
    was changed meanwhile, or can't move, is refused and the rest still go. Only
    the next step forward is allowed here: never a jump, a step back or a cancel.
    Every check comes before its move, so a refused order is left untouched; the
    moves made are saved together at the end.
    """
    moved: list[str] = []
    refused: list[dict] = []
    done: set[str] = set()
    for public_id, from_status, to in moves:
        if public_id in done:
            continue
        done.add(public_id)
        found = db.scalar(select(Order.id).where(Order.public_id == public_id))
        order = s.lock(db, found) if found else None
        if order is None:
            refused.append({"public_id": public_id, "number": None, "message": "No such order."})
            continue
        if order.status != from_status:
            refused.append({
                "public_id": public_id,
                "number": order.number,
                "message": f"Changed meanwhile: it is now {order.status.replace('_', ' ')}.",
            })
            continue
        if to != s.next_forward(order.status) or not s.allowed(order.status, to, s.ADMIN):
            refused.append({
                "public_id": public_id,
                "number": order.number,
                "message": f"Can't go from {order.status.replace('_', ' ')} to "
                f"{to.replace('_', ' ')} here.",
            })
            continue
        s.move(db, order, to, actor=s.ADMIN)
        moved.append(public_id)
    db.commit()
    return {"moved": moved, "refused": refused}
