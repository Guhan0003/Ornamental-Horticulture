"""Customer passwords, and the counters that stop them being guessed

- `users.password_hash`: a bcrypt hash, empty for every account that exists
  today (they came in with Google or a code, and keep signing in that way until
  they choose a password with "forgot password").
- `sign_in_failures`: refused sign-in attempts counted per client address and
  per email or phone (held as an HMAC), shaped exactly like the SignInFailure
  model. Kept apart from the admin's login_attempts so the two lockouts, and the
  pruning of each, never touch the other's rows.

Purely additive, and nothing reads either unless ACCOUNTS_ENABLED is on, so it
can run before the code that uses them is deployed. No server defaults, as in
0008: rows are written through the models.

Revision ID: 0010
Revises: 0009
Create Date: 2026-11-30
"""
from alembic import op
import sqlalchemy as sa

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Batch mode, so SQLite in development can take the column away again.
    with op.batch_alter_table("users") as batch:
        batch.add_column(sa.Column("password_hash", sa.String(100), nullable=True))

    op.create_table(
        "sign_in_failures",
        sa.Column("key", sa.String(80), primary_key=True),
        sa.Column("failures", sa.Integer(), nullable=False),
        sa.Column("last_failure_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    # Every customer's password goes with this: they can still sign in with a
    # code or Google.
    op.drop_table("sign_in_failures")
    with op.batch_alter_table("users") as batch:
        batch.drop_column("password_hash")
