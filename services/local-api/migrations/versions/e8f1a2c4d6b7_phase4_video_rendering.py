"""phase 4 video rendering fields

Revision ID: e8f1a2c4d6b7
Revises: 9c1707e63a50
Create Date: 2026-12-11
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "e8f1a2c4d6b7"
down_revision = "9c1707e63a50"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("video_task") as batch:
        batch.add_column(
            sa.Column("progress_message", sa.String(length=200), nullable=True)
        )
        batch.add_column(
            sa.Column(
                "orientation",
                sa.String(length=16),
                nullable=False,
                server_default="LANDSCAPE",
            )
        )
        batch.add_column(
            sa.Column(
                "template_version",
                sa.String(length=24),
                nullable=False,
                server_default="phase4-v1",
            )
        )
        batch.add_column(
            sa.Column("idempotency_key", sa.String(length=160), nullable=True)
        )
        batch.add_column(
            sa.Column("highlight_id", sa.String(length=48), nullable=True)
        )
        batch.add_column(
            sa.Column("timeline_json", sa.JSON(), nullable=False, server_default="{}")
        )
        batch.add_column(
            sa.Column("params_json", sa.JSON(), nullable=False, server_default="{}")
        )
        batch.add_column(sa.Column("output_path", sa.Text(), nullable=True))
        batch.add_column(
            sa.Column(
                "cancel_requested",
                sa.Boolean(),
                nullable=False,
                server_default=sa.text("0"),
            )
        )
        batch.create_foreign_key(
            "fk_video_task_highlight_id",
            "highlight",
            ["highlight_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch.create_index(
            "ix_video_task_idempotency_key", ["idempotency_key"], unique=True
        )
        batch.create_index(
            "ix_video_task_session_type",
            ["session_id", "task_type", "orientation"],
        )

    with op.batch_alter_table("video_asset") as batch:
        batch.add_column(
            sa.Column(
                "orientation",
                sa.String(length=16),
                nullable=False,
                server_default="LANDSCAPE",
            )
        )
        batch.add_column(
            sa.Column(
                "quality_report_json",
                sa.JSON(),
                nullable=False,
                server_default="{}",
            )
        )


def downgrade() -> None:
    with op.batch_alter_table("video_asset") as batch:
        batch.drop_column("quality_report_json")
        batch.drop_column("orientation")

    with op.batch_alter_table("video_task") as batch:
        batch.drop_index("ix_video_task_session_type")
        batch.drop_index("ix_video_task_idempotency_key")
        batch.drop_constraint("fk_video_task_highlight_id", type_="foreignkey")
        batch.drop_column("cancel_requested")
        batch.drop_column("output_path")
        batch.drop_column("params_json")
        batch.drop_column("timeline_json")
        batch.drop_column("highlight_id")
        batch.drop_column("idempotency_key")
        batch.drop_column("template_version")
        batch.drop_column("orientation")
        batch.drop_column("progress_message")
