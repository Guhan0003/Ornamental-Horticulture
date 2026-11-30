"""
Migration 0010 adds customers' passwords and the table that counts wrong ones,
and takes them away again without touching anything else a customer has.
"""

import logging

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config

from app.core.config import settings
from tests.test_customer_migration import count, insert_session, insert_user, tables
from tests.test_price_migration import BACKEND


@pytest.fixture
def at_revision_0009(tmp_path, monkeypatch):
    """A database with every migration up to the one before this."""
    url = f"sqlite:///{tmp_path / 'shop.db'}"
    monkeypatch.setattr(settings, "DATABASE_URL", url)
    monkeypatch.chdir(BACKEND)

    # alembic's env.py reconfigures logging; don't let that leak into other tests.
    loggers = {name: getattr(l, "disabled", False) for name, l in logging.root.manager.loggerDict.items()}
    config = Config(str(BACKEND / "alembic.ini"))
    command.upgrade(config, "0009")
    engine = sa.create_engine(url)

    yield config, engine
    engine.dispose()
    for name, disabled in loggers.items():
        logging.getLogger(name).disabled = disabled


def columns(engine, table):
    return {column["name"] for column in sa.inspect(engine).get_columns(table)}


def test_existing_customers_have_no_password_yet(at_revision_0009):
    config, engine = at_revision_0009
    with engine.begin() as connection:
        insert_user(connection, email="ama@example.com")

    command.upgrade(config, "0010")

    assert "sign_in_failures" in tables(engine)
    with engine.connect() as connection:
        assert connection.execute(sa.text("SELECT password_hash FROM users")).all() == [(None,)]


def test_downgrading_keeps_every_customer_and_their_sessions(at_revision_0009):
    config, engine = at_revision_0009
    command.upgrade(config, "0010")
    with engine.begin() as connection:
        insert_session(connection, insert_user(connection, email="ama@example.com"))
        connection.execute(sa.text("UPDATE users SET password_hash = 'hash'"))

    command.downgrade(config, "0009")

    assert "sign_in_failures" not in tables(engine)
    assert "password_hash" not in columns(engine, "users")
    with engine.connect() as connection:
        assert count(connection, "users") == 1
        assert count(connection, "user_sessions") == 1

    # And it can come back.
    command.upgrade(config, "0010")
    assert "password_hash" in columns(engine, "users")
