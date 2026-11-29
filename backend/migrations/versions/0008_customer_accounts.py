"""Customer accounts: who they are, how they sign in, where their plants go

Six tables for the accounts module (ACCOUNTS_AND_ORDERS.md §4), shaped exactly
like app/models/customer.py: `users`, and five that hang off it, each removed
with its user (ON DELETE CASCADE). The admin login uses none of them.

Purely additive, and nothing reads these tables unless ACCOUNTS_ENABLED is on,
so it can run before the code that uses them is deployed.

Every constraint and index is named here, so a downgrade can find them on
Postgres and SQLite alike. There are no server defaults: every row is written
through the models, which fill in their own defaults, and `users.public_id`, a
random value, could not have a database default anyway.

Revision ID: 0008
Revises: 0007
Create Date: 2026-11-29
"""
from alembic import op
import sqlalchemy as sa

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def _timestamp(name: str, nullable: bool = False) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def _user_id(table: str, nullable: bool = False) -> sa.Column:
    return sa.Column(
        "user_id",
        sa.Integer(),
        sa.ForeignKey("users.id", name=f"fk_{table}_user_id_users", ondelete="CASCADE"),
        nullable=nullable,
    )


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("public_id", sa.String(32), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("email", sa.String(254), nullable=True),
        _timestamp("email_verified_at", nullable=True),
        sa.Column("phone_e164", sa.String(16), nullable=True),
        _timestamp("phone_verified_at", nullable=True),
        sa.Column("avatar_url", sa.String(500), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("marketing_opt_in", sa.Boolean(), nullable=False),
        _timestamp("created_at"),
        _timestamp("updated_at"),
        _timestamp("last_login_at", nullable=True),
        sa.UniqueConstraint("email", name="uq_users_email"),
        sa.UniqueConstraint("phone_e164", name="uq_users_phone_e164"),
    )
    # unique=True with index=True on the model: one unique index, no separate constraint.
    op.create_index("ix_users_public_id", "users", ["public_id"], unique=True)

    op.create_table(
        "user_identities",
        sa.Column("id", sa.Integer(), primary_key=True),
        _user_id("user_identities"),
        sa.Column("provider", sa.String(20), nullable=False),
        sa.Column("provider_subject", sa.String(255), nullable=False),
        sa.Column("email_at_provider", sa.String(254), nullable=False),
        _timestamp("created_at"),
        sa.UniqueConstraint(
            "provider",
            "provider_subject",
            name="uq_user_identities_provider_provider_subject",
        ),
    )
    op.create_index("ix_user_identities_user_id", "user_identities", ["user_id"])

    op.create_table(
        "user_sessions",
        sa.Column("id", sa.Integer(), primary_key=True),
        _user_id("user_sessions"),
        sa.Column("token_hash", sa.String(64), nullable=False),
        _timestamp("created_at"),
        _timestamp("last_used_at"),
        _timestamp("expires_at"),
        _timestamp("revoked_at", nullable=True),
        sa.Column("user_agent", sa.String(300), nullable=False),
        sa.Column("ip", sa.String(64), nullable=False),
    )
    op.create_index("ix_user_sessions_user_id", "user_sessions", ["user_id"])
    op.create_index("ix_user_sessions_token_hash", "user_sessions", ["token_hash"], unique=True)

    op.create_table(
        "otp_challenges",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("channel", sa.String(10), nullable=False),
        sa.Column("destination", sa.String(254), nullable=False),
        sa.Column("purpose", sa.String(20), nullable=False),
        sa.Column("code_hash", sa.String(64), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        _timestamp("expires_at"),
        _timestamp("consumed_at", nullable=True),
        sa.Column("ip", sa.String(64), nullable=False),
        _user_id("otp_challenges", nullable=True),
        _timestamp("created_at"),
    )
    # What the sending limits count: per destination, per IP, per hour.
    op.create_index("ix_otp_challenges_destination", "otp_challenges", ["destination"])
    op.create_index("ix_otp_challenges_ip", "otp_challenges", ["ip"])
    op.create_index("ix_otp_challenges_created_at", "otp_challenges", ["created_at"])

    op.create_table(
        "addresses",
        sa.Column("id", sa.Integer(), primary_key=True),
        _user_id("addresses"),
        sa.Column("label", sa.String(20), nullable=False),
        sa.Column("recipient_name", sa.String(120), nullable=False),
        sa.Column("recipient_phone", sa.String(16), nullable=False),
        sa.Column("line1", sa.String(200), nullable=False),
        sa.Column("line2", sa.String(200), nullable=False),
        sa.Column("landmark", sa.String(120), nullable=False),
        sa.Column("city", sa.String(100), nullable=False),
        sa.Column("district", sa.String(100), nullable=False),
        sa.Column("state", sa.String(100), nullable=False),
        sa.Column("pincode", sa.String(6), nullable=False),
        sa.Column("country", sa.String(2), nullable=False),
        sa.Column("latitude", sa.Float(), nullable=True),
        sa.Column("longitude", sa.Float(), nullable=True),
        sa.Column("is_default", sa.Boolean(), nullable=False),
        _timestamp("created_at"),
        _timestamp("updated_at"),
        _timestamp("deleted_at", nullable=True),
    )
    op.create_index("ix_addresses_user_id", "addresses", ["user_id"])

    op.create_table(
        "user_consents",
        sa.Column("id", sa.Integer(), primary_key=True),
        _user_id("user_consents"),
        sa.Column("document", sa.String(20), nullable=False),
        sa.Column("version", sa.String(40), nullable=False),
        _timestamp("accepted_at"),
        sa.Column("ip", sa.String(64), nullable=False),
    )
    op.create_index("ix_user_consents_user_id", "user_consents", ["user_id"])


def downgrade() -> None:
    # Every customer, and everything they saved, goes with this. Take a backup
    # first (python scripts/backup.py) on any database that has real customers.
    op.drop_index("ix_user_consents_user_id", table_name="user_consents")
    op.drop_table("user_consents")

    op.drop_index("ix_addresses_user_id", table_name="addresses")
    op.drop_table("addresses")

    op.drop_index("ix_otp_challenges_created_at", table_name="otp_challenges")
    op.drop_index("ix_otp_challenges_ip", table_name="otp_challenges")
    op.drop_index("ix_otp_challenges_destination", table_name="otp_challenges")
    op.drop_table("otp_challenges")

    op.drop_index("ix_user_sessions_token_hash", table_name="user_sessions")
    op.drop_index("ix_user_sessions_user_id", table_name="user_sessions")
    op.drop_table("user_sessions")

    op.drop_index("ix_user_identities_user_id", table_name="user_identities")
    op.drop_table("user_identities")

    op.drop_index("ix_users_public_id", table_name="users")
    op.drop_table("users")
