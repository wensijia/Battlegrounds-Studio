"""add game session deleted_at

Revision ID: d7e3a1c9f5b2
Revises: b0b1862fe00a
Create Date: 2026-12-11
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "d7e3a1c9f5b2"
down_revision = "b0b1862fe00a"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("game_session") as batch_op:
        batch_op.add_column(sa.Column("deleted_at", sa.DateTime(), nullable=True))
        batch_op.create_index(
            "ix_game_session_deleted", ["profile_id", "deleted_at"], unique=False
        )


def downgrade() -> None:
    with op.batch_alter_table("game_session") as batch_op:
        batch_op.drop_index("ix_game_session_deleted")
        batch_op.drop_column("deleted_at")
