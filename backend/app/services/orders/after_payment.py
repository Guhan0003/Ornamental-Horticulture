"""
The after-payment trigger: what happens because money arrived.

When a payment is recorded, `schedule` writes one task per action for what
happened, in the same transaction as the payment and its record. So a task can
never be lost: if the server stops a moment after the payment is saved, the
task is saved too, and runs the next time `run_due` does.

What happened (the trigger) and what to do about it (its actions):

    order_paid         the payment placed the order     -> "Order received" email
    paid_after_cancel  money for a cancelled order      -> nothing yet (refund due)
    paid_twice         a second payment for a paid one  -> nothing yet (refund due)
    paid_by_hand       the shop recorded money itself   -> nothing yet

To add an action: write a function `(db, order, payment) -> None` that raises
when it did not work, put it in ACTIONS, and name it under its trigger in
TRIGGERS. Nothing else changes. An action must be safe to run twice (it may run
again if the server stops between doing it and saving that it was done).

`run_due` runs every task that is due, oldest first. Each task is claimed before
it runs (a short lease on `run_after`), so two requests running at once never
both run it. A task that fails waits 1, 2, 4 ... minutes (at most 6 hours)
and tries again, up to MAX_ATTEMPTS tries; then it stays "failed", with its last
error, for the shop to see. It runs right after a payment is saved, and again
whenever orders are read (cancelling.expire_stale), so a failed one is retried
without a scheduler.
"""

import logging
from collections.abc import Callable
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models.order import AfterPaymentTask, Order, Payment
from app.services.orders import emails

logger = logging.getLogger("stomatalworld.after_payment")

ORDER_PAID = "order_paid"
PAID_AFTER_CANCEL = "paid_after_cancel"
PAID_TWICE = "paid_twice"
PAID_BY_HAND = "paid_by_hand"

PENDING = "pending"
DONE = "done"
FAILED = "failed"

MAX_ATTEMPTS = 8
LEASE = timedelta(minutes=2)
LONGEST_WAIT = timedelta(hours=6)
# At most this many tasks per run, so a customer's request is never held long.
RUN_AT_MOST = 10


def _email_order_received(db: Session, order: Order, payment: Payment) -> None:
    emails.deliver_order_received(db, order)


Action = Callable[[Session, Order, Payment], None]

ACTIONS: dict[str, Action] = {
    "email_order_received": _email_order_received,
}

TRIGGERS: dict[str, tuple[str, ...]] = {
    ORDER_PAID: ("email_order_received",),
    PAID_AFTER_CANCEL: (),
    PAID_TWICE: (),
    PAID_BY_HAND: (),
}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def schedule(db: Session, order: Order, payment: Payment, trigger: str, now: datetime) -> None:
    """
    Write the tasks for `trigger`. The caller's transaction commits them with the
    payment. An unknown trigger is a programming error, so it raises.
    """
    for action in TRIGGERS[trigger]:
        db.add(
            AfterPaymentTask(
                order_id=order.id,
                payment_id=payment.id,
                trigger=trigger,
                action=action,
                status=PENDING,
                attempts=0,
                run_after=now,
                last_error="",
                created_at=now,
            )
        )


def _wait_after(attempts: int) -> timedelta:
    return min(timedelta(minutes=2 ** max(attempts - 1, 0)), LONGEST_WAIT)


def _claim(db: Session, task_id: int, now: datetime) -> bool:
    claimed = db.execute(
        update(AfterPaymentTask)
        .where(
            AfterPaymentTask.id == task_id,
            AfterPaymentTask.status == PENDING,
            AfterPaymentTask.run_after <= now,
        )
        .values(run_after=now + LEASE, attempts=AfterPaymentTask.attempts + 1)
        .execution_options(synchronize_session=False)
    )
    db.commit()
    return claimed.rowcount == 1


def _run_one(db: Session, task_id: int, now: datetime) -> None:
    task = db.get(AfterPaymentTask, task_id, populate_existing=True)
    action = ACTIONS.get(task.action)
    order = db.get(Order, task.order_id)
    payment = db.get(Payment, task.payment_id)
    try:
        if action is None:
            raise LookupError(f"No action named {task.action!r}.")
        action(db, order, payment)
    except Exception as exc:  # noqa: BLE001 - one failed task must not stop the others
        db.rollback()
        task = db.get(AfterPaymentTask, task_id, populate_existing=True)
        task.last_error = f"{type(exc).__name__}: {exc}"[:500]
        if task.attempts >= MAX_ATTEMPTS or action is None:
            task.status = FAILED
            logger.error(
                "After-payment task %s (%s, order %s) failed for good: %s",
                task.id, task.action, order.number if order else task.order_id, task.last_error,
            )
        else:
            task.run_after = now + _wait_after(task.attempts)
            logger.warning(
                "After-payment task %s (%s) failed, try %s of %s: %s",
                task.id, task.action, task.attempts, MAX_ATTEMPTS, task.last_error,
            )
        db.commit()
        return
    task.status = DONE
    task.done_at = _now()
    task.last_error = ""
    db.commit()


def list_tasks(db: Session, status: str | None = None, limit: int = 50) -> list[dict]:
    """The latest tasks, newest first, optionally only one status, for the dashboard."""
    query = select(AfterPaymentTask, Order.number, Order.public_id).join(
        Order, Order.id == AfterPaymentTask.order_id
    )
    if status:
        query = query.where(AfterPaymentTask.status == status)
    rows = db.execute(
        query.order_by(AfterPaymentTask.created_at.desc(), AfterPaymentTask.id.desc()).limit(limit)
    ).all()
    return [
        {
            "id": task.id,
            "order_number": number,
            "order_id": public_id,
            "trigger": task.trigger,
            "action": task.action,
            "status": task.status,
            "attempts": task.attempts,
            "run_after": task.run_after,
            "last_error": task.last_error,
            "created_at": task.created_at,
            "done_at": task.done_at,
        }
        for task, number, public_id in rows
    ]


def retry(db: Session, task_id: int) -> bool:
    """
    The shop's "Try again" on a task that failed for good: it starts over, and
    runs now. Returns False when there is no such failed task.
    """
    now = _now()
    reopened = db.execute(
        update(AfterPaymentTask)
        .where(AfterPaymentTask.id == task_id, AfterPaymentTask.status == FAILED)
        .values(status=PENDING, attempts=0, run_after=now)
        .execution_options(synchronize_session=False)
    )
    db.commit()
    if reopened.rowcount != 1:
        return False
    run_due(db, now)
    return True


def run_due(db: Session, now: datetime | None = None) -> int:
    """
    Run the tasks that are due. Returns how many ran (done or not). Never
    raises: a payment or a page must not fail because a follow-up did.
    """
    now = now or _now()
    try:
        due = list(
            db.scalars(
                select(AfterPaymentTask.id)
                .where(AfterPaymentTask.status == PENDING, AfterPaymentTask.run_after <= now)
                .order_by(AfterPaymentTask.run_after, AfterPaymentTask.id)
                .limit(RUN_AT_MOST)
            )
        )
        ran = 0
        for task_id in due:
            if _claim(db, task_id, now):
                _run_one(db, task_id, now)
                ran += 1
        return ran
    except Exception:  # noqa: BLE001
        db.rollback()
        logger.exception("Running the after-payment tasks stopped early")
        return 0
