"""Add ``notification_jobs.released_at`` (issue #281).

The time a held owner notification was last released; null for a job that was
never released. The upgrade changes no existing row. Both directions use a plain
``ALTER TABLE`` rather than batch mode, so SQLite does not rebuild the table and
its rows, unique key and CHECK constraints are untouched. After the downgrade
the release times are gone, and released jobs are timed from ``created_at``.

Revision ID: 0003
Revises: 0002
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "notification_jobs", sa.Column("released_at", sa.DateTime(timezone=True), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("notification_jobs", "released_at")
