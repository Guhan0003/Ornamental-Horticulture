"""
Order numbers: SW-YYMMDD-NNNN, the day in India and the order's place in that day,
from 0001. Easy to read out on the phone, and sorted the way they were placed.

Each IST day has one row in order_number_counters. Taking a number is one
statement, an INSERT that on a clash adds one to the day's row and returns it
(ON CONFLICT DO UPDATE ... RETURNING, on Postgres and SQLite alike). The row
stays locked until the order's transaction ends, so two orders placed at the same
moment wait for each other instead of taking the same number; and an order that
fails rolls its number back with it.
"""

from datetime import datetime, timedelta, timezone

from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.orm import Session

from app.models.order import OrderNumberCounter

PREFIX = "SW"
IST = timezone(timedelta(hours=5, minutes=30), "IST")


def ist_day(moment: datetime) -> str:
    """YYMMDD of the day it is in India at this moment."""
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(IST).strftime("%y%m%d")


def format_number(day: str, sequence: int) -> str:
    # Four digits, more only on a day with ten thousand orders.
    return f"{PREFIX}-{day}-{sequence:04d}"


def allocate(db: Session, moment: datetime) -> str:
    """The next number for the IST day of `moment`. Inside the caller's transaction."""
    day = ist_day(moment)
    dialect = db.get_bind().dialect.name
    if dialect == "postgresql":
        insert = postgresql.insert
    elif dialect == "sqlite":
        insert = sqlite.insert
    else:  # pragma: no cover - the shop runs on these two only
        raise RuntimeError(f"Order numbers are not built for {dialect}.")

    statement = (
        insert(OrderNumberCounter)
        .values(day=day, last=1)
        .on_conflict_do_update(
            index_elements=[OrderNumberCounter.day],
            set_={"last": OrderNumberCounter.last + 1},
        )
        .returning(OrderNumberCounter.last)
    )
    return format_number(day, db.execute(statement).scalar_one())
