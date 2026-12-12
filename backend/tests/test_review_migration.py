"""
Migration 0014 creates the review tables exactly as the models describe them,
holds their rules in the database, and takes them away again.
"""

import logging

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config

from app.core.config import settings
from tests.test_customer_migration import insert, insert_user, schema_differences, tables
from tests.test_order_migration import insert_order
from tests.test_price_migration import BACKEND

REVIEW_TABLES = {"reviews", "review_media", "review_reminders"}
NOW = "2026-12-11 10:00:00"


@pytest.fixture
def migrated(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path / 'shop.db'}"
    monkeypatch.setattr(settings, "DATABASE_URL", url)
    monkeypatch.chdir(BACKEND)
    loggers = {name: getattr(l, "disabled", False) for name, l in logging.root.manager.loggerDict.items()}
    config = Config(str(BACKEND / "alembic.ini"))
    command.upgrade(config, "0014")
    engine = sa.create_engine(url)

    @sa.event.listens_for(engine, "connect")
    def _foreign_keys_on(dbapi_connection, _record):
        dbapi_connection.execute("PRAGMA foreign_keys=ON")

    yield config, engine
    engine.dispose()
    for name, disabled in loggers.items():
        logging.getLogger(name).disabled = disabled


def insert_review(connection, user_id, order_id, **fields):
    values = dict(
        public_id="r1", source="order", user_id=user_id, order_id=order_id, plant_slug="peace-lily",
        plant_name="Peace Lily", plant_image_url="", author_name="Ama", author_city="Chennai",
        rating=5, body="", status="pending", revision=1, created_at=NOW, submitted_at=NOW, updated_at=NOW,
    )
    insert(connection, "reviews", **{**values, **fields})
    return connection.execute(sa.text("SELECT max(id) FROM reviews")).scalar_one()


def insert_media(connection, review_id, user_id):
    insert(
        connection, "review_media", public_id="m1", review_id=review_id, user_id=user_id,
        plant_slug="peace-lily", kind="photo", status="ready", storage_key="photos/x.webp",
        content_type="image/webp", size_bytes=1, position=0, created_at=NOW,
    )


def test_the_tables_are_the_models(migrated):
    config, engine = migrated
    assert REVIEW_TABLES <= tables(engine)
    command.upgrade(config, "head")
    assert schema_differences(engine) == []


def test_it_can_be_undone_and_done_again(migrated):
    config, engine = migrated
    command.downgrade(config, "0013")
    assert not tables(engine) & REVIEW_TABLES
    assert "ix_orders_delivered_at" not in {i["name"] for i in sa.inspect(engine).get_indexes("orders")}
    command.upgrade(config, "0014")
    assert REVIEW_TABLES <= tables(engine)


@pytest.mark.parametrize(
    "wrong", [{"rating": 0}, {"rating": 6}, {"status": "public"}, {"source": "google"}, {"revision": 0}]
)
def test_the_database_refuses_a_review_that_makes_no_sense(migrated, wrong):
    _, engine = migrated
    with engine.begin() as connection:
        user_id = insert_user(connection)
    with pytest.raises(sa.exc.IntegrityError), engine.begin() as connection:
        insert_review(connection, user_id, None, **wrong)


def test_one_review_of_a_plant_each(migrated):
    _, engine = migrated
    with engine.begin() as connection:
        user_id = insert_user(connection)
        insert_review(connection, user_id, None)
        insert_review(connection, user_id, None, public_id="r2", plant_slug="zz-plant")
        # Nobody's: a deleted account, or one from WhatsApp.
        insert_review(connection, None, None, public_id="r3", source="whatsapp")
        insert_review(connection, None, None, public_id="r4", source="whatsapp")
    with pytest.raises(sa.exc.IntegrityError), engine.begin() as connection:
        insert_review(connection, user_id, None, public_id="r5")


def test_deleting_a_review_does_not_lose_track_of_its_files(migrated):
    _, engine = migrated
    with engine.begin() as connection:
        user_id = insert_user(connection)
        order_id = insert_order(connection, user_id)
        insert_media(connection, insert_review(connection, user_id, order_id), user_id)
    with engine.begin() as connection:
        connection.execute(sa.text("DELETE FROM orders"))
        assert connection.execute(sa.text("SELECT order_id FROM reviews")).all() == [(None,)]
        connection.execute(sa.text("DELETE FROM reviews"))
        assert connection.execute(sa.text("SELECT review_id, storage_key FROM review_media")).all() == [
            (None, "photos/x.webp")
        ]
