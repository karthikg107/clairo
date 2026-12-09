"""free tier: 2 analyses per week instead of 2 for life

Revision ID: 20261209_0001
Revises: 20240709_0001
Create Date: 2026-12-09 00:00:00.000000

CLR-025 — users.free_period_started_at marks the start of the current
7-day free window (see app/services/quota.py). Existing users start with
NULL, so everyone on the free tier gets a fresh weekly allowance.
"""
import sqlalchemy as sa

from alembic import op

revision = "20261209_0001"
down_revision = "20240709_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("free_period_started_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("users", "free_period_started_at")
