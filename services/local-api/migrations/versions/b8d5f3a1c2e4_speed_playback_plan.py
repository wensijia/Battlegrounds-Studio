"""speed playback plan

Revision ID: b8d5f3a1c2e4
Revises: a7c4e2f9b1d3
Create Date: 2026-12-12
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import app.models.base  # noqa: F401

revision: str = "b8d5f3a1c2e4"
down_revision: str | None = "a7c4e2f9b1d3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "video_playback_plan",
        sa.Column("id", sa.String(length=48), nullable=False),
        sa.Column("profile_id", sa.String(length=48), nullable=False),
        sa.Column("session_id", sa.String(length=48), nullable=False),
        sa.Column("template_id", sa.String(length=64), nullable=False),
        sa.Column("template_version", sa.String(length=32), nullable=False),
        sa.Column("config_hash", sa.String(length=32), nullable=False),
        sa.Column("strategy", sa.String(length=32), nullable=False),
        sa.Column("target_duration_ms", sa.Integer(), nullable=True),
        sa.Column("source_duration_ms", sa.Integer(), nullable=False),
        sa.Column("output_duration_ms", sa.Integer(), nullable=False),
        sa.Column(
            "reachable", sa.Boolean(), nullable=False, server_default=sa.text("1")
        ),
        sa.Column("segments_json", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("warnings_json", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("edited_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["profile_id"], ["user_profile.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["session_id"], ["game_session.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "session_id", "template_id", name="uq_video_playback_plan_session_template"
        ),
    )
    op.create_index(
        "ix_video_playback_plan_profile_session",
        "video_playback_plan",
        ["profile_id", "session_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_video_playback_plan_profile_session", table_name="video_playback_plan"
    )
    op.drop_table("video_playback_plan")
