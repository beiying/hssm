"""证据等级字段退役（用户 2026-12-10 拍板「整体退役」）

Revision ID: 0016_retire_evidence_level
Create Date: 2026-12-10

删除 4 张表的 evidence_level 列：knowledge_documents / knowledge_citations /
state_citations / risk_citations。该字段自 G5 起为 D05 占位（值域 demo-a/demo-b，
管理台自由文本），仅作引用标签透传、不参与检索排序 / 校验墙 / 演示态判定。
downgrade 以可空列加回——历史取值不可恢复（如实登记）。
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0016_retire_evidence_level"
down_revision: str | None = "0015_ocr_task_selection"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLES = (
    "knowledge_documents",
    "knowledge_citations",
    "state_citations",
    "risk_citations",
)


def upgrade() -> None:
    for table in _TABLES:
        op.drop_column(table, "evidence_level")


def downgrade() -> None:
    # 以可空列加回：原列 NOT NULL 的历史取值已随 upgrade 删除，不可恢复
    for table in _TABLES:
        op.add_column(table, sa.Column("evidence_level", sa.String(20), nullable=True))
