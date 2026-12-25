"""管理台运行时分析依据配置

Revision ID: 0021_runtime_ai_settings
Revises: 0020_report_indicator_aliases
Create Date: 2026-12-25

runtime_settings：管理员覆盖 AI_EVIDENCE_MODE / AI_KNOWLEDGE_TOP_K /
KNOWLEDGE_MIN_SCORE；无行时回落环境默认。
ai_analysis_tasks 补 knowledge_top_k / knowledge_min_score 执行时点快照
（存量行可空，新任务必写）。
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0021_runtime_ai_settings"
down_revision: str | None = "0020_report_indicator_aliases"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "runtime_settings",
        sa.Column("key", sa.String(length=64), primary_key=True),
        sa.Column("value", sa.String(length=64), nullable=False),
        sa.Column("updated_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.add_column(
        "ai_analysis_tasks",
        sa.Column("knowledge_top_k", sa.Integer(), nullable=True),
    )
    op.add_column(
        "ai_analysis_tasks",
        sa.Column("knowledge_min_score", sa.Float(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("ai_analysis_tasks", "knowledge_min_score")
    op.drop_column("ai_analysis_tasks", "knowledge_top_k")
    op.drop_table("runtime_settings")
