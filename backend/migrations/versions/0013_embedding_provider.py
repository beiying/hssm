"""Knowledge-embedding（卡 B）：knowledge_documents.embedding_provider 列

Revision ID: 0013_embedding_provider
Revises: 0012_ai_triple_engine
Create Date: 2026-11-29

- 新列 embedding_provider String(60) NOT NULL DEFAULT 'local_hash'：记录文档
  向量所属嵌入空间（local_hash 或 openai_compatible:<模型名>），存量全部为
  hash 向量故回填 local_hash；search_chunks 只召回与当前 Provider 同名的
  文档——切换 Provider/模型后旧向量不参与召回，经全量重嵌入翻新
- downgrade：删列（文档与向量数据不动）
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0013_embedding_provider"
down_revision: str | None = "0012_ai_triple_engine"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "knowledge_documents",
        sa.Column(
            "embedding_provider",
            sa.String(60),
            nullable=False,
            server_default="local_hash",
        ),
    )


def downgrade() -> None:
    op.drop_column("knowledge_documents", "embedding_provider")
