"""
Migration 0009 gives every plant one default size priced exactly as the plant is,
creates the cart and wishlist tables, and takes them all away again.
"""

import logging

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config

from app.core.config import settings
from tests.test_customer_migration import count, insert, insert_user, schema_differences
from tests.test_price_migration import BACKEND

NEW_TABLES = {"plant_variants", "carts", "cart_items", "wishlist_items"}
NOW = "2026-11-29 10:00:00"


@pytest.fixture
def at_revision_0008(tmp_path, monkeypatch):
    """A database with every migration up to the one before this."""
    url = f"sqlite:///{tmp_path / 'shop.db'}"
    monkeypatch.setattr(settings, "DATABASE_URL", url)
    monkeypatch.chdir(BACKEND)

    # alembic's env.py reconfigures logging; don't let that leak into other tests.
    loggers = {name: getattr(l, "disabled", False) for name, l in logging.root.manager.loggerDict.items()}
    config = Config(str(BACKEND / "alembic.ini"))
    command.upgrade(config, "0008")
    engine = sa.create_engine(url)

    @sa.event.listens_for(engine, "connect")
    def _foreign_keys_on(dbapi_connection, _record):
        dbapi_connection.execute("PRAGMA foreign_keys=ON")

    yield config, engine
    engine.dispose()
    for name, disabled in loggers.items():
        logging.getLogger(name).disabled = disabled


def insert_plant(connection, slug, price=None, original=None, note="", availability="in_stock"):
    insert(
        connection,
        "plants",
        slug=slug,
        common_name=slug.title(),
        scientific_name="",
        image='{"url": "/a.webp"}',
        gallery="[]",
        profile="{}",
        snap="A plant.",
        deep_dive="[]",
        price_minor=price,
        original_price_minor=original,
        currency="INR",
        price_note=note,
        availability=availability,
        created_at="2026-01-01 09:00:00",
        updated_at="2026-02-01 09:00:00",
    )
    return connection.execute(
        sa.text("SELECT id FROM plants WHERE slug = :s"), {"s": slug}
    ).scalar_one()


def tables(engine):
    return set(sa.inspect(engine).get_table_names())


def insert_variant(connection, plant_id, label, is_default):
    insert(
        connection,
        "plant_variants",
        plant_id=plant_id,
        label=label,
        currency="INR",
        price_note="",
        availability="in_stock",
        sort_order=1,
        is_default=is_default,
        created_at=NOW,
        updated_at=NOW,
    )


# ------------------------------------------------------------------ upgrade


def test_every_plant_gets_one_default_size_priced_as_it_is(at_revision_0008):
    config, engine = at_revision_0008
    with engine.begin() as connection:
        insert_plant(connection, "peace-lily", 39900, 49900, "with white decor pot")
        insert_plant(connection, "zz-plant", 29900, availability="ask")
        # No price at all, and sold out: copied as they are.
        insert_plant(connection, "monstera-albo", availability="sold_out")

    command.upgrade(config, "0009")

    with engine.connect() as connection:
        rows = connection.execute(
            sa.text(
                "SELECT p.slug, v.label, v.sku, v.price_minor, v.original_price_minor,"
                " v.currency, v.price_note, v.availability, v.stock_quantity,"
                " v.sort_order, v.is_default, v.created_at, v.updated_at"
                " FROM plant_variants v JOIN plants p ON p.id = v.plant_id ORDER BY p.slug"
            )
        ).all()

    assert [tuple(row) for row in rows] == [
        ("monstera-albo", "", None, None, None, "INR", "", "sold_out", None, 0, 1,
         "2026-01-01 09:00:00", "2026-02-01 09:00:00"),
        ("peace-lily", "", None, 39900, 49900, "INR", "with white decor pot", "in_stock", None, 0, 1,
         "2026-01-01 09:00:00", "2026-02-01 09:00:00"),
        ("zz-plant", "", None, 29900, None, "INR", "", "ask", None, 0, 1,
         "2026-01-01 09:00:00", "2026-02-01 09:00:00"),
    ]


def test_an_empty_shop_migrates_to_no_sizes(at_revision_0008):
    config, engine = at_revision_0008
    command.upgrade(config, "0009")

    assert NEW_TABLES <= tables(engine)
    with engine.connect() as connection:
        assert count(connection, "plant_variants") == 0


def test_a_plant_cannot_have_two_defaults(at_revision_0008):
    config, engine = at_revision_0008
    with engine.begin() as connection:
        plant_id = insert_plant(connection, "peace-lily", 39900)
    command.upgrade(config, "0009")

    # Any number of other sizes is fine...
    with engine.begin() as connection:
        insert_variant(connection, plant_id, "6-inch pot", False)
        insert_variant(connection, plant_id, "8-inch pot", False)

    # ...but not a second default.
    with pytest.raises(sa.exc.IntegrityError), engine.begin() as connection:
        insert_variant(connection, plant_id, "10-inch pot", True)


def test_each_plant_may_have_its_own_default(at_revision_0008):
    config, engine = at_revision_0008
    command.upgrade(config, "0009")
    with engine.begin() as connection:
        first = insert_plant(connection, "peace-lily")
        second = insert_plant(connection, "zz-plant")
        insert_variant(connection, first, "", True)
        insert_variant(connection, second, "", True)
        assert count(connection, "plant_variants") == 2


def insert_cart_line(connection, user_id, variant_id):
    insert(connection, "carts", user_id=user_id, created_at=NOW, updated_at=NOW)
    cart_id = connection.execute(sa.text("SELECT id FROM carts")).scalar_one()
    insert(connection, "cart_items", cart_id=cart_id, variant_id=variant_id, quantity=1, added_at=NOW)
    return cart_id


def test_deleting_a_plant_takes_its_sizes_cart_lines_and_saves_with_it(at_revision_0008):
    config, engine = at_revision_0008
    with engine.begin() as connection:
        plant_id = insert_plant(connection, "peace-lily", 39900)
    command.upgrade(config, "0009")

    with engine.begin() as connection:
        user_id = insert_user(connection)
        variant_id = connection.execute(sa.text("SELECT id FROM plant_variants")).scalar_one()
        insert_cart_line(connection, user_id, variant_id)
        insert(connection, "wishlist_items", user_id=user_id, plant_id=plant_id, added_at=NOW)

    with engine.begin() as connection:
        connection.execute(sa.text("DELETE FROM plants WHERE id = :id"), {"id": plant_id})

    with engine.connect() as connection:
        for table in ("plant_variants", "cart_items", "wishlist_items"):
            assert count(connection, table) == 0
        # The cart itself is the customer's, not the plant's.
        assert count(connection, "carts") == 1


def test_one_line_per_size_in_a_cart(at_revision_0008):
    config, engine = at_revision_0008
    with engine.begin() as connection:
        insert_plant(connection, "peace-lily", 39900)
    command.upgrade(config, "0009")
    with engine.begin() as connection:
        user_id = insert_user(connection)
        variant_id = connection.execute(sa.text("SELECT id FROM plant_variants")).scalar_one()
        cart_id = insert_cart_line(connection, user_id, variant_id)

    with pytest.raises(sa.exc.IntegrityError), engine.begin() as connection:
        insert(connection, "cart_items", cart_id=cart_id, variant_id=variant_id, quantity=2, added_at=NOW)

    # And one cart per customer.
    with pytest.raises(sa.exc.IntegrityError), engine.begin() as connection:
        insert(connection, "carts", user_id=user_id, created_at=NOW, updated_at=NOW)


def test_deleting_a_customer_takes_their_cart_and_saves(at_revision_0008):
    config, engine = at_revision_0008
    with engine.begin() as connection:
        plant_id = insert_plant(connection, "peace-lily", 39900)
    command.upgrade(config, "0009")
    with engine.begin() as connection:
        user_id = insert_user(connection)
        variant_id = connection.execute(sa.text("SELECT id FROM plant_variants")).scalar_one()
        insert_cart_line(connection, user_id, variant_id)
        insert(connection, "wishlist_items", user_id=user_id, plant_id=plant_id, added_at=NOW)

    with engine.begin() as connection:
        connection.execute(sa.text("DELETE FROM users WHERE id = :id"), {"id": user_id})

    with engine.connect() as connection:
        for table in ("carts", "cart_items", "wishlist_items"):
            assert count(connection, table) == 0
        assert count(connection, "plant_variants") == 1


# ------------------------------------------------------------------ the models


def test_the_migrated_schema_is_the_models(at_revision_0008):
    """The partial index, the foreign keys and every column, as autogenerate sees them."""
    config, engine = at_revision_0008
    command.upgrade(config, "head")

    assert schema_differences(engine) == []


def test_the_comparison_would_notice_the_new_tables_missing(at_revision_0008):
    _, engine = at_revision_0008

    added = {diff[1].name for diff in schema_differences(engine) if diff[0] == "add_table"}

    assert NEW_TABLES <= added


# ------------------------------------------------------------------ downgrade


def test_downgrading_takes_the_tables_away_and_leaves_the_plants(at_revision_0008):
    config, engine = at_revision_0008
    with engine.begin() as connection:
        insert_plant(connection, "peace-lily", 39900)
    command.upgrade(config, "0009")

    command.downgrade(config, "0008")

    assert not tables(engine) & NEW_TABLES
    with engine.connect() as connection:
        assert connection.execute(sa.text("SELECT price_minor FROM plants")).scalar_one() == 39900

    # And it can come back, backfilling again.
    command.upgrade(config, "0009")
    with engine.connect() as connection:
        assert count(connection, "plant_variants") == 1
