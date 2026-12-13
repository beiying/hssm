"""来源类型字段退役（用户 2026-12-12 拍板「彻底移除」）

Revision ID: 0017_retire_source_type
Create Date: 2026-12-12

删除 4 张表的 source_type 列：knowledge_documents / knowledge_citations /
state_citations / risk_citations。该字段自 G5 起为载体/体裁标签
（manual / guideline / textbook 等自由文本），仅作引用标签透传，
不参与检索排序 / 校验墙 / 演示态判定；出处由 source_name、体裁语义
由 doc_kind 覆盖。downgrade 以可空列加回——历史取值不可恢复（如实登记）。
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0017_retire_source_type"
down_revision: str | None = "0016_retire_evidence_level"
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
        op.drop_column(table, "source_type")


def downgrade() -> None:
    # 以可空列加回：原列 NOT NULL 的历史取值已随 upgrade 删除，不可恢复
    for table in _TABLES:
        op.add_column(table, sa.Column("source_type", sa.String(30), nullable=True))
