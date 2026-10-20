"""G3：标准指标字典 + OCR 指标行 + 人工校验状态机

Revision ID: 0003_g3_indicators
Revises: 0002_g2_files
Create Date: 2026-10-19

- 新增 indicator_dictionary（D02 未交付，插入 is_demo=true 演示夹具）
- 新增 ocr_indicators（raw 与 normalized 并存，ocr_original 不可变快照）
- ocr_tasks 增加 confirmed_by/confirmed_at/calculated_at
- 状态语义迁移：历史 parsed → waiting_review（开发库仅演示数据，已获用户确认）
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from app.rules.fixtures import indicator_dictionary as fixtures

revision: str = "0003_g3_indicators"
down_revision: str | None = "0002_g2_files"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_dictionary_table = sa.table(
    "indicator_dictionary",
    sa.column("code", sa.String),
    sa.column("standard_name", sa.String),
    sa.column("aliases", sa.JSON),
    sa.column("category", sa.String),
    sa.column("standard_unit", sa.String),
    sa.column("unit_conversion", sa.JSON),
    sa.column("is_demo", sa.Boolean),
    sa.column("source", sa.String),
    sa.column("version", sa.String),
)


def upgrade() -> None:
    op.create_table(
        "indicator_dictionary",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("code", sa.String(length=30), nullable=False, unique=True, index=True),
        sa.Column("standard_name", sa.String(length=100), nullable=False),
        sa.Column("aliases", sa.JSON(), nullable=False),
        sa.Column("category", sa.String(length=50), nullable=False),
        sa.Column("standard_unit", sa.String(length=30), nullable=False),
        sa.Column("unit_conversion", sa.JSON(), nullable=True),
        sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("source", sa.String(length=200), nullable=False),
        sa.Column("version", sa.String(length=30), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )

    op.create_table(
        "ocr_indicators",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "ocr_task_id", sa.Integer(), sa.ForeignKey("ocr_tasks.id"), nullable=False, index=True
        ),
        sa.Column("raw_name", sa.String(length=200), nullable=False),
        sa.Column("raw_value", sa.String(length=100), nullable=True),
        sa.Column("raw_unit", sa.String(length=50), nullable=True),
        sa.Column("raw_reference_range", sa.String(length=100), nullable=True),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("flag", sa.String(length=20), nullable=False, server_default="normal"),
        sa.Column("needs_review", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column(
            "normalized_indicator_id",
            sa.Integer(),
            sa.ForeignKey("indicator_dictionary.id"),
            nullable=True,
        ),
        sa.Column("normalized_value", sa.Float(), nullable=True),
        sa.Column("normalized_unit", sa.String(length=30), nullable=True),
        sa.Column("ocr_original", sa.JSON(), nullable=False),
        sa.Column("edited_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("edited_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reviewed_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )

    op.add_column(
        "ocr_tasks",
        sa.Column("confirmed_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
    )
    op.add_column("ocr_tasks", sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("ocr_tasks", sa.Column("calculated_at", sa.DateTime(timezone=True), nullable=True))

    # 状态语义迁移：G2 的 parsed 统一改为 waiting_review（开发库仅演示数据）
    op.execute("UPDATE ocr_tasks SET status = 'waiting_review' WHERE status = 'parsed'")

    op.bulk_insert(
        _dictionary_table,
        [
            {
                "code": e["code"],
                "standard_name": e["standard_name"],
                "aliases": e["aliases"],
                "category": e["category"],
                "standard_unit": e["standard_unit"],
                "unit_conversion": e["unit_conversion"],
                "is_demo": True,
                "source": fixtures.FIXTURE_SOURCE,
                "version": fixtures.FIXTURE_VERSION,
            }
            for e in fixtures.ENTRIES
        ],
    )


def downgrade() -> None:
    op.execute("UPDATE ocr_tasks SET status = 'parsed' WHERE status = 'waiting_review'")
    op.drop_column("ocr_tasks", "calculated_at")
    op.drop_column("ocr_tasks", "confirmed_at")
    op.drop_column("ocr_tasks", "confirmed_by")
    op.drop_table("ocr_indicators")
    op.execute("DELETE FROM indicator_dictionary")
    op.drop_table("indicator_dictionary")
