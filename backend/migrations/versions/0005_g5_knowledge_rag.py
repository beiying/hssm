"""G5：知识库 / RAG 检索底座（知识文档 + 向量分块两张表 + 演示夹具）

Revision ID: 0005_g5_knowledge
Revises: 0004_g4_state
Create Date: 2026-10-21

- CREATE EXTENSION IF NOT EXISTS vector：共享库已由其他租户安装于 public
  （2026-10-21 实测 no-op 不报错，不卸载）
- knowledge_documents / knowledge_chunks（embedding vector(256)）
- D05 未交付：演示合成文档 12 篇 / 48 chunk 随迁移版本化插入（is_demo=true，
  向量由 LocalHashEmbedding 在迁移内确定性计算，干净库可完整重建）
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from app.knowledge.fixtures import knowledge_documents as fixtures
from app.knowledge.local_hash_embedding import LocalHashEmbedding
from app.knowledge.provider import EMBEDDING_DIM
from app.knowledge.vector_type import VectorColumn

revision: str = "0005_g5_knowledge"
down_revision: str | None = "0004_g4_state"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_documents_table = sa.table(
    "knowledge_documents",
    sa.column("id", sa.Integer),
    sa.column("title", sa.String),
    sa.column("source_type", sa.String),
    sa.column("source_name", sa.String),
    sa.column("version", sa.String),
    sa.column("system", sa.String),
    sa.column("evidence_level", sa.String),
    sa.column("status", sa.String),
    sa.column("is_demo", sa.Boolean),
)

_chunks_table = sa.table(
    "knowledge_chunks",
    sa.column("document_id", sa.Integer),
    sa.column("seq", sa.Integer),
    sa.column("content", sa.Text),
    sa.column("section", sa.String),
    sa.column("page", sa.Integer),
    sa.column("embedding", VectorColumn(EMBEDDING_DIM)),
)


def upgrade() -> None:
    # pgvector：已安装则 no-op；扩展属共享库其他租户，此处不指定 schema、也不卸载
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    op.create_table(
        "knowledge_documents",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("source_type", sa.String(length=30), nullable=False, index=True),
        sa.Column("source_name", sa.String(length=200), nullable=False),
        sa.Column("version", sa.String(length=30), nullable=False, index=True),
        sa.Column("system", sa.String(length=20), nullable=True, index=True),
        sa.Column("evidence_level", sa.String(length=20), nullable=False),
        sa.Column(
            "status", sa.String(length=20), nullable=False,
            server_default="active", index=True,
        ),
        sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_table(
        "knowledge_chunks",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "document_id", sa.Integer(), sa.ForeignKey("knowledge_documents.id"),
            nullable=False, index=True,
        ),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("section", sa.String(length=100), nullable=False),
        sa.Column("page", sa.Integer(), nullable=False),
        sa.Column("embedding", VectorColumn(EMBEDDING_DIM), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("document_id", "seq", name="uq_knowledge_chunks_doc_seq"),
    )

    # D05 未交付：演示合成文档与分块（向量确定性计算）随迁移版本化入库。
    # 本修订时点 evidence_level / source_type 仍为 NOT NULL；0016 / 0017 起夹具
    # 不再携带这两字段，此处按当时演示占位补回，供 0005→0016 可读。
    doc_rows, chunk_rows = fixtures.build_fixture_rows(LocalHashEmbedding())
    historical_levels = (
        "demo-a", "demo-b", "demo-a", "demo-a", "demo-b", "demo-a",
        "demo-b", "demo-a", "demo-a", "demo-b", "demo-a", "demo-a",
    )
    if len(doc_rows) != len(historical_levels):
        raise RuntimeError("知识夹具篇数与 0005 历史证据等级占位不一致")
    for row, level in zip(doc_rows, historical_levels, strict=True):
        row.setdefault("evidence_level", level)
        row.setdefault("source_type", "demo_synthetic")
    op.bulk_insert(_documents_table, doc_rows)
    op.bulk_insert(_chunks_table, chunk_rows)

    # 夹具使用显式主键插入，重置自增序列保证后续正式插入不冲突
    conn = op.get_bind()
    for table in ("knowledge_documents", "knowledge_chunks"):
        conn.execute(
            sa.text(
                f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), "
                f"(SELECT COALESCE(MAX(id), 1) FROM {table}))"
            )
        )


def downgrade() -> None:
    op.drop_table("knowledge_chunks")
    op.drop_table("knowledge_documents")
    # 不执行 DROP EXTENSION：vector 扩展属共享库其他租户
