"""Knowledge-evidence-mode（卡 A 批 1）：知识库依据模式数据层

Revision ID: 0014_knowledge_evidence
Revises: 0013_embedding_provider
Create Date: 2026-12-02

- knowledge_documents.doc_kind String(20) NOT NULL DEFAULT 'literature'：文档类型
  （literature=文献按系统向量检索；rule_state / rule_risk / rule_intervention=规则型
  三子类，每次分析全量装载并按契约段投喂），存量全部回填 literature
- ai_analysis_tasks.evidence_mode String(20) NOT NULL DEFAULT 'rule_corpus'：任务执行
  时点生效的 AI_EVIDENCE_MODE 快照，存量任务全部为规则语料模式
- knowledge_citations.kind / risk_citations.kind String(20) NOT NULL DEFAULT 'literature'：
  引用快照的依据类型（与 doc_kind 同值域），存量引用全部为文献
- intervention_results.citations JSON NULL：干预类别级引用快照列表
- 新表 state_citations：与 knowledge_citations 同构（state_result_id →
  system_state_results，含 kind）；快照字段对知识表不设外键（追溯优先）
- downgrade：删新表 / 新列（数据不动）
- Prompt v2 种子（三 *_system key）随后续批次写入本迁移
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0014_knowledge_evidence"
down_revision: str | None = "0013_embedding_provider"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "knowledge_documents",
        sa.Column("doc_kind", sa.String(20), nullable=False, server_default="literature"),
    )
    op.add_column(
        "ai_analysis_tasks",
        sa.Column(
            "evidence_mode", sa.String(20), nullable=False, server_default="rule_corpus"
        ),
    )
    for table in ("knowledge_citations", "risk_citations"):
        op.add_column(
            table,
            sa.Column("kind", sa.String(20), nullable=False, server_default="literature"),
        )
    op.add_column("intervention_results", sa.Column("citations", sa.JSON(), nullable=True))

    op.create_table(
        "state_citations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "state_result_id", sa.Integer(), sa.ForeignKey("system_state_results.id"),
            nullable=False, index=True,
        ),
        # 以下为快照字段：document_id/chunk_id/source_id 不设外键（追溯优先）
        sa.Column("source_id", sa.Integer(), nullable=False),
        sa.Column("document_id", sa.Integer(), nullable=False),
        sa.Column("chunk_id", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("source_type", sa.String(length=30), nullable=False),
        sa.Column("version", sa.String(length=30), nullable=False),
        sa.Column("page", sa.Integer(), nullable=False),
        sa.Column("section", sa.String(length=100), nullable=False),
        sa.Column("quote", sa.Text(), nullable=False),
        sa.Column("evidence_level", sa.String(length=20), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False, server_default="literature"),
        sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )


def downgrade() -> None:
    op.drop_table("state_citations")
    op.drop_column("intervention_results", "citations")
    for table in ("risk_citations", "knowledge_citations"):
        op.drop_column(table, "kind")
    op.drop_column("ai_analysis_tasks", "evidence_mode")
    op.drop_column("knowledge_documents", "doc_kind")
