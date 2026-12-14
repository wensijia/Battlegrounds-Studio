"""phase 4 full replay template

Revision ID: a7c4e2f9b1d3
Revises: e8f1a2c4d6b7
Create Date: 2026-12-12
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import app.models.base  # noqa: F401

revision: str = "a7c4e2f9b1d3"
down_revision: str | None = "e8f1a2c4d6b7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("video_task") as batch:
        batch.add_column(sa.Column("template_id", sa.String(length=64), nullable=True))
    op.execute("UPDATE video_task SET template_id = 'phase4-v1' WHERE template_id IS NULL")
    with op.batch_alter_table("video_task") as batch:
        batch.alter_column(
            "template_id",
            existing_type=sa.String(length=64),
            nullable=False,
            server_default="battlegrounds_full_replay",
        )

    with op.batch_alter_table("video_asset") as batch:
        batch.add_column(sa.Column("template_id", sa.String(length=64), nullable=True))

    op.create_table(
        "video_template",
        sa.Column("id", sa.String(length=48), nullable=False),
        sa.Column("profile_id", sa.String(length=48), nullable=False),
        sa.Column("template_id", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("version", sa.String(length=32), nullable=False),
        sa.Column("config_json", sa.JSON(), nullable=False),
        sa.Column("created_at", app.models.base.UTCDateTime(), nullable=False),
        sa.Column("updated_at", app.models.base.UTCDateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["profile_id"],
            ["user_profile.id"],
            name=op.f("fk_video_template_profile_id_user_profile"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_video_template")),
        sa.UniqueConstraint(
            "profile_id",
            "template_id",
            name="uq_video_template_profile_template",
        ),
    )
    with op.batch_alter_table("video_template") as batch:
        batch.create_index(
            "ix_video_template_profile", ["profile_id", "template_id"], unique=False
        )


def downgrade() -> None:
    with op.batch_alter_table("video_template") as batch:
        batch.drop_index("ix_video_template_profile")
    op.drop_table("video_template")

    with op.batch_alter_table("video_asset") as batch:
        batch.drop_column("template_id")

    with op.batch_alter_table("video_task") as batch:
        batch.drop_column("template_id")
