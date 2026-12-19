"""Create the single-admin authentication tables.

Revision ID: 0001_admin_auth
Revises:
"""

import sqlalchemy as sa
from alembic import op

revision = "0001_admin_auth"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "admin_accounts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("email", sa.String(254), nullable=False, unique=True),
        sa.Column("password_hash", sa.String(512), nullable=False),
        sa.CheckConstraint("id = 1", name="one_admin_only"),
    )
    op.create_table(
        "admin_sessions",
        sa.Column("token_digest", sa.String(64), primary_key=True),
        sa.Column(
            "admin_id",
            sa.Integer(),
            sa.ForeignKey("admin_accounts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "login_attempt_windows",
        sa.Column("client_address", sa.String(128), primary_key=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("login_attempt_windows")
    op.drop_table("admin_sessions")
    op.drop_table("admin_accounts")
