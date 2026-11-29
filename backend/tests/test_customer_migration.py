"""
Migration 0008 creates the six customer tables exactly as app/models/customer.py
describes them, and takes them away again.
"""

import logging

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext

import app.models  # noqa: F401  (registers every table on Base.metadata)
from app.core.config import settings
from app.db.base import Base
from tests.test_price_migration import BACKEND

CUSTOMER_TABLES = {
    "users",
    "user_identities",
    "user_sessions",
    "otp_challenges",
    "addresses",
    "user_consents",
}

NOW = "2026-11-29 10:00:00"


@pytest.fixture
def at_revision_0007(tmp_path, monkeypatch):
    """An empty database that has had every migration up to the one before this."""
    url = f"sqlite:///{tmp_path / 'shop.db'}"
    monkeypatch.setattr(settings, "DATABASE_URL", url)
    monkeypatch.chdir(BACKEND)

    # alembic's env.py reconfigures logging; don't let that leak into other tests.
    loggers = {name: getattr(l, "disabled", False) for name, l in logging.root.manager.loggerDict.items()}
    config = Config(str(BACKEND / "alembic.ini"))
    command.upgrade(config, "0007")
    engine = sa.create_engine(url)

    # SQLite only honours foreign keys, and so ON DELETE CASCADE, when asked to.
    @sa.event.listens_for(engine, "connect")
    def _foreign_keys_on(dbapi_connection, _record):
        dbapi_connection.execute("PRAGMA foreign_keys=ON")

    yield config, engine
    engine.dispose()
    for name, disabled in loggers.items():
        logging.getLogger(name).disabled = disabled


def tables(engine):
    return set(sa.inspect(engine).get_table_names())


def insert(connection, table, **values):
    columns = ", ".join(values)
    placeholders = ", ".join(f":{name}" for name in values)
    return connection.execute(
        sa.text(f"INSERT INTO {table} ({columns}) VALUES ({placeholders})"), values
    )


def insert_user(connection, public_id="pub-1", email=None, phone=None):
    insert(
        connection,
        "users",
        public_id=public_id,
        name="Ama",
        email=email,
        phone_e164=phone,
        avatar_url="",
        status="active",
        marketing_opt_in=False,
        created_at=NOW,
        updated_at=NOW,
    )
    return connection.execute(
        sa.text("SELECT id FROM users WHERE public_id = :p"), {"p": public_id}
    ).scalar_one()


def insert_identity(connection, user_id, subject="google-sub-1"):
    insert(
        connection,
        "user_identities",
        user_id=user_id,
        provider="google",
        provider_subject=subject,
        email_at_provider="ama@example.com",
        created_at=NOW,
    )


def insert_session(connection, user_id, token_hash="a" * 64):
    insert(
        connection,
        "user_sessions",
        user_id=user_id,
        token_hash=token_hash,
        created_at=NOW,
        last_used_at=NOW,
        expires_at="2026-12-29 10:00:00",
        user_agent="pytest",
        ip="127.0.0.1",
    )


def insert_address(connection, user_id):
    insert(
        connection,
        "addresses",
        user_id=user_id,
        label="Home",
        recipient_name="Ama",
        recipient_phone="+919876543210",
        line1="12, Green Flats",
        line2="Anna Nagar",
        landmark="",
        city="Chennai",
        district="Chennai",
        state="Tamil Nadu",
        pincode="600040",
        country="IN",
        is_default=True,
        created_at=NOW,
        updated_at=NOW,
    )


def count(connection, table):
    return connection.execute(sa.text(f"SELECT COUNT(*) FROM {table}")).scalar_one()


# ------------------------------------------------------------------ upgrade


def test_upgrading_creates_the_six_tables(at_revision_0007):
    config, engine = at_revision_0007
    assert not tables(engine) & CUSTOMER_TABLES

    command.upgrade(config, "0008")

    assert CUSTOMER_TABLES <= tables(engine)


def test_a_customer_and_what_hangs_off_them_can_be_stored(at_revision_0007):
    config, engine = at_revision_0007
    command.upgrade(config, "0008")

    with engine.begin() as connection:
        user_id = insert_user(connection, email="ama@example.com", phone="+919876543210")
        insert_identity(connection, user_id)
        insert_session(connection, user_id)
        insert_address(connection, user_id)

    with engine.connect() as connection:
        for table in ("users", "user_identities", "user_sessions", "addresses"):
            assert count(connection, table) == 1


def test_a_user_may_have_neither_email_nor_phone_yet(at_revision_0007):
    """Both are nullable, and two empty ones are not a clash."""
    config, engine = at_revision_0007
    command.upgrade(config, "0008")

    with engine.begin() as connection:
        insert_user(connection, public_id="pub-1")
        insert_user(connection, public_id="pub-2")
        assert count(connection, "users") == 2


@pytest.mark.parametrize(
    "second",
    [
        {"public_id": "pub-1", "email": "other@example.com"},
        {"public_id": "pub-2", "email": "ama@example.com"},
        {"public_id": "pub-2", "phone": "+919876543210"},
    ],
    ids=["public_id", "email", "phone_e164"],
)
def test_a_user_column_that_must_be_unique_is(at_revision_0007, second):
    config, engine = at_revision_0007
    command.upgrade(config, "0008")
    with engine.begin() as connection:
        insert_user(connection, public_id="pub-1", email="ama@example.com", phone="+919876543210")

    with pytest.raises(sa.exc.IntegrityError), engine.begin() as connection:
        insert_user(connection, **second)


def test_one_google_account_is_one_identity(at_revision_0007):
    config, engine = at_revision_0007
    command.upgrade(config, "0008")
    with engine.begin() as connection:
        first = insert_user(connection, public_id="pub-1")
        second = insert_user(connection, public_id="pub-2")
        insert_identity(connection, first, subject="google-sub-1")
        # The same subject at another provider is a different person.
        insert(
            connection,
            "user_identities",
            user_id=second,
            provider="apple",
            provider_subject="google-sub-1",
            email_at_provider="",
            created_at=NOW,
        )

    with pytest.raises(sa.exc.IntegrityError), engine.begin() as connection:
        insert_identity(connection, second, subject="google-sub-1")


def test_a_refresh_token_hash_is_unique(at_revision_0007):
    config, engine = at_revision_0007
    command.upgrade(config, "0008")
    with engine.begin() as connection:
        user_id = insert_user(connection)
        insert_session(connection, user_id, token_hash="b" * 64)

    with pytest.raises(sa.exc.IntegrityError), engine.begin() as connection:
        insert_session(connection, user_id, token_hash="b" * 64)


def test_removing_a_user_removes_what_hangs_off_them(at_revision_0007):
    config, engine = at_revision_0007
    command.upgrade(config, "0008")
    with engine.begin() as connection:
        user_id = insert_user(connection)
        insert_identity(connection, user_id)
        insert_session(connection, user_id)
        insert_address(connection, user_id)

    with engine.begin() as connection:
        connection.execute(sa.text("DELETE FROM users WHERE id = :id"), {"id": user_id})

    with engine.connect() as connection:
        for table in ("user_identities", "user_sessions", "addresses"):
            assert count(connection, table) == 0


# ------------------------------------------------------------------ the models


def schema_differences(engine):
    with engine.connect() as connection:
        context = MigrationContext.configure(connection, opts={"compare_type": True})
        return compare_metadata(context, Base.metadata)


def test_the_migrated_schema_is_the_models(at_revision_0007):
    """
    Types, lengths, nullability, unique constraints, indexes and foreign keys,
    as autogenerate sees them.

    No filter is needed: the older migrations match their models too, so any
    difference at all is a real one. If one ever appears in an older table,
    narrow this to CUSTOMER_TABLES rather than ignoring it here. Upgraded to
    head, not 0008, so later models are held to their migrations as well.
    """
    config, engine = at_revision_0007
    command.upgrade(config, "head")

    assert schema_differences(engine) == []


def test_the_comparison_would_notice_a_missing_table(at_revision_0007):
    """The check above is only worth something if it can fail."""
    _, engine = at_revision_0007

    added = {diff[1].name for diff in schema_differences(engine) if diff[0] == "add_table"}

    assert CUSTOMER_TABLES <= added


# ------------------------------------------------------------------ downgrade


def test_downgrading_takes_the_tables_away_again(at_revision_0007):
    config, engine = at_revision_0007
    command.upgrade(config, "0008")
    with engine.begin() as connection:
        insert_address(connection, insert_user(connection))

    command.downgrade(config, "0007")

    assert not tables(engine) & CUSTOMER_TABLES
    assert {"plants", "site_settings"} <= tables(engine)

    # And it can come back.
    command.upgrade(config, "0008")
    assert CUSTOMER_TABLES <= tables(engine)
