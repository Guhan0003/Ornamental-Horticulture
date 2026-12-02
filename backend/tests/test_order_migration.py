"""
Migration 0011 creates the order tables exactly as the models describe them,
keeps an order when its customer or plant goes, and takes them all away again.
"""

import logging

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config

from app.core.config import settings
from tests.test_customer_migration import count, insert, insert_user, schema_differences
from tests.test_price_migration import BACKEND
from tests.test_variant_migration import insert_plant, insert_variant, tables

ORDER_TABLES = {
    "orders",
    "order_items",
    "order_events",
    "payments",
    "payment_events",
    "order_number_counters",
}
NOW = "2026-12-01 10:00:00"


@pytest.fixture
def at_revision_0010(tmp_path, monkeypatch):
    """A throwaway SQLite file with every migration up to the one before this."""
    url = f"sqlite:///{tmp_path / 'shop.db'}"
    monkeypatch.setattr(settings, "DATABASE_URL", url)
    monkeypatch.chdir(BACKEND)

    # alembic's env.py reconfigures logging; don't let that leak into other tests.
    loggers = {name: getattr(l, "disabled", False) for name, l in logging.root.manager.loggerDict.items()}
    config = Config(str(BACKEND / "alembic.ini"))
    command.upgrade(config, "0010")
    engine = sa.create_engine(url)

    @sa.event.listens_for(engine, "connect")
    def _foreign_keys_on(dbapi_connection, _record):
        dbapi_connection.execute("PRAGMA foreign_keys=ON")

    yield config, engine
    engine.dispose()
    for name, disabled in loggers.items():
        logging.getLogger(name).disabled = disabled


def insert_order(connection, user_id, number="SW-261201-0001", key="key-1"):
    insert(
        connection,
        "orders",
        public_id=f"pub-{number}",
        number=number,
        user_id=user_id,
        status="placed",
        payment_status="due",
        payment_provider="none",
        channel="web",
        currency="INR",
        item_count=1,
        subtotal_minor=39900,
        delivery_fee_minor=0,
        total_minor=39900,
        contact_name="Ama",
        contact_phone="+919876543210",
        recipient_name="Ama",
        recipient_phone="+919876543210",
        line1="4B Lotus Apartments",
        line2="",
        landmark="",
        city="Chennai",
        district="",
        state="Tamil Nadu",
        pincode="600017",
        country="IN",
        customer_note="",
        idempotency_key=key,
        placed_at=NOW,
        cancel_reason="",
        created_at=NOW,
        updated_at=NOW,
    )
    return connection.execute(
        sa.text("SELECT id FROM orders WHERE number = :n"), {"n": number}
    ).scalar_one()


def insert_item(connection, order_id, plant_id, variant_id):
    insert(
        connection,
        "order_items",
        order_id=order_id,
        plant_id=plant_id,
        variant_id=variant_id,
        plant_slug="peace-lily",
        plant_name="Peace Lily",
        scientific_name="",
        variant_label="",
        image_url="/a.webp",
        unit_price_minor=39900,
        quantity=1,
        line_total_minor=39900,
        stock_taken=False,
    )


def test_upgrading_creates_the_order_tables(at_revision_0010):
    config, engine = at_revision_0010
    assert not tables(engine) & ORDER_TABLES

    command.upgrade(config, "0011")

    assert ORDER_TABLES <= tables(engine)


def test_the_migrated_schema_is_the_models(at_revision_0010):
    config, engine = at_revision_0010
    command.upgrade(config, "head")

    assert schema_differences(engine) == []


def test_the_comparison_would_notice_the_order_tables_missing(at_revision_0010):
    _, engine = at_revision_0010

    added = {diff[1].name for diff in schema_differences(engine) if diff[0] == "add_table"}

    assert ORDER_TABLES <= added


def test_an_order_outlives_its_customer_and_its_plant(at_revision_0010):
    config, engine = at_revision_0010
    with engine.begin() as connection:
        plant_id = insert_plant(connection, "peace-lily", 39900)
        insert_variant(connection, plant_id, "", True)
    command.upgrade(config, "0011")

    with engine.begin() as connection:
        user_id = insert_user(connection)
        variant_id = connection.execute(sa.text("SELECT id FROM plant_variants")).scalar_one()
        order_id = insert_order(connection, user_id)
        insert_item(connection, order_id, plant_id, variant_id)

    with engine.begin() as connection:
        connection.execute(sa.text("DELETE FROM plants"))
        connection.execute(sa.text("DELETE FROM users"))

    with engine.connect() as connection:
        assert connection.execute(sa.text("SELECT user_id FROM orders")).all() == [(None,)]
        assert connection.execute(
            sa.text("SELECT plant_id, variant_id, plant_name FROM order_items")
        ).all() == [(None, None, "Peace Lily")]


def test_deleting_an_order_takes_its_lines_events_and_payments(at_revision_0010):
    config, engine = at_revision_0010
    command.upgrade(config, "0011")
    with engine.begin() as connection:
        order_id = insert_order(connection, insert_user(connection))
        insert_item(connection, order_id, None, None)
        insert(connection, "order_events", order_id=order_id, to_status="placed",
               actor="customer", note="", created_at=NOW)
        insert(connection, "payments", order_id=order_id, provider="manual", amount_minor=39900,
               currency="INR", status="succeeded", method="", failure_reason="",
               created_at=NOW, updated_at=NOW)

    with engine.begin() as connection:
        connection.execute(sa.text("DELETE FROM orders"))

    with engine.connect() as connection:
        for table in ("order_items", "order_events", "payments"):
            assert count(connection, table) == 0, table


def test_one_order_per_checkout_attempt_and_numbers_are_unique(at_revision_0010):
    config, engine = at_revision_0010
    command.upgrade(config, "0011")
    with engine.begin() as connection:
        user_id = insert_user(connection)
        insert_order(connection, user_id)

    with pytest.raises(sa.exc.IntegrityError), engine.begin() as connection:
        insert_order(connection, user_id, number="SW-261201-0002", key="key-1")
    with pytest.raises(sa.exc.IntegrityError), engine.begin() as connection:
        insert_order(connection, user_id, number="SW-261201-0001", key="key-2")


def test_downgrading_takes_the_tables_away_and_upgrading_brings_them_back(at_revision_0010):
    config, engine = at_revision_0010
    command.upgrade(config, "0011")
    with engine.begin() as connection:
        insert_order(connection, insert_user(connection))

    command.downgrade(config, "0010")

    assert not tables(engine) & ORDER_TABLES
    assert {"users", "plants", "carts"} <= tables(engine)
    with engine.connect() as connection:
        assert count(connection, "users") == 1

    command.upgrade(config, "0011")
    assert ORDER_TABLES <= tables(engine)
