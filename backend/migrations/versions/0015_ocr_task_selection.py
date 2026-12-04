"""OCR 报告勾选参与 AI 分析（用户 2026-12-04 需求）

Revision ID: 0015_ocr_task_selection
Create Date: 2026-12-04

ocr_tasks.selected_for_analysis BOOLEAN NOT NULL DEFAULT true：存量已校验（calculable）报告
与新建任务默认选中；取消勾选的任务全链路不参与 AI 分析（输入快照 / 指标 Tab / 报告 /
发布门禁）。downgrade 删列。
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0015_ocr_task_selection"
down_revision: str | None = "0014_knowledge_evidence"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "ocr_tasks",
        sa.Column(
            "selected_for_analysis", sa.Boolean(), nullable=False, server_default=sa.true()
        ),
    )


def downgrade() -> None:
    op.drop_column("ocr_tasks", "selected_for_analysis")
