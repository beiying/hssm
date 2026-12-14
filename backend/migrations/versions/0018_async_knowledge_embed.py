"""知识导入异步嵌入（用户 2026-12-14 拍板方案①）

Revision ID: 0018_async_knowledge_embed
Create Date: 2026-12-14

knowledge_chunks.embedding 改可空（导入同步落库时为 NULL，worker 嵌入后回填）；
knowledge_documents 新增 embed_error（嵌入失败原因，供管理台展示与重试）。
文档 status 新增取值 embedding / embed_failed（varchar 无需 DDL）。
downgrade：删除 embedding 为 NULL 的块后恢复 NOT NULL 并删列（半成品块不保留）。
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0018_async_knowledge_embed"
down_revision: str | None = "0017_retire_source_type"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column("knowledge_chunks", "embedding", nullable=True)
    op.add_column(
        "knowledge_documents",
        sa.Column("embed_error", sa.String(500), nullable=True),
    )


def downgrade() -> None:
    op.execute("DELETE FROM knowledge_chunks WHERE embedding IS NULL")
    op.alter_column("knowledge_chunks", "embedding", nullable=False)
    op.drop_column("knowledge_documents", "embed_error")
