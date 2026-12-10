"""add game session hero name

Revision ID: c3a91f4e2b70
Revises: 8109e6c872c1
Create Date: 2026-12-10 21:30:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c3a91f4e2b70"
down_revision: str | None = "8109e6c872c1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "game_session",
        sa.Column("hero_name", sa.String(length=120), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("game_session", "hero_name")
