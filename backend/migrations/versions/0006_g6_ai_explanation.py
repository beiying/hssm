"""G6：AI 异步解读四张表（任务/版本层/三维解释/结论级引用快照）

Revision ID: 0006_g6_ai
Revises: 0005_g5_knowledge
Create Date: 2026-10-21

- ai_analysis_tasks：状态机 pending/running/succeeded/failed/cancelled/expired
  （expired 枚举预留，超期策略待业务定义）+ 触发人/模型版本/规则与知识版本快照
- ai_analysis_versions：generated 原始层 / doctor_edited 医生编辑层（parent 指针
  串编辑链；编辑留痕人/时间/原因；doctor_status 采纳/存疑/待处理）
- ai_explanations：一条解释=一个结论单元（system × dimension 三维）
- knowledge_citations：引用全字段快照；document_id/chunk_id 刻意不设外键——
  知识库后续替换/删除不影响已生成引用（追溯优先）
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006_g6_ai"
down_revision: str | None = "0005_g5_knowledge"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "ai_analysis_tasks",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "case_id", sa.Integer(), sa.ForeignKey("analysis_cases.id"),
            nullable=False, index=True,
        ),
        sa.Column("status", sa.String(length=20), nullable=False, index=True),
        sa.Column("model_version", sa.String(length=60), nullable=False),
        sa.Column("triggered_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("rule_set_version", sa.String(length=100), nullable=True),
        sa.Column("knowledge_version", sa.String(length=200), nullable=True),
        sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )

    op.create_table(
        "ai_analysis_versions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "task_id", sa.Integer(), sa.ForeignKey("ai_analysis_tasks.id"),
            nullable=False, index=True,
        ),
        sa.Column("layer", sa.String(length=20), nullable=False),
        sa.Column("parent_version_id", sa.Integer(), nullable=True),
        sa.Column("customer_draft", sa.Text(), nullable=True),
        sa.Column("doctor_status", sa.String(length=20), nullable=False,
                  server_default="pending"),
        sa.Column("edited_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("edited_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("edit_reason", sa.Text(), nullable=True),
        sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )

    op.create_table(
        "ai_explanations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "version_id", sa.Integer(), sa.ForeignKey("ai_analysis_versions.id"),
            nullable=False, index=True,
        ),
        sa.Column("system", sa.String(length=20), nullable=False),
        sa.Column("dimension", sa.String(length=20), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("evidence_status", sa.String(length=20), nullable=False),
        sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint(
            "version_id", "system", "dimension", name="uq_ai_explanations_ver_sys_dim"
        ),
    )

    op.create_table(
        "knowledge_citations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "explanation_id", sa.Integer(), sa.ForeignKey("ai_explanations.id"),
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
        sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )


def downgrade() -> None:
    op.drop_table("knowledge_citations")
    op.drop_table("ai_explanations")
    op.drop_table("ai_analysis_versions")
    op.drop_table("ai_analysis_tasks")
