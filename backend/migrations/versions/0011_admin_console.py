"""Admin-console：Prompt 入库 + 转正台账 + 管理台加列

Revision ID: 0011_admin_console
Revises: 0010_g10_report_publishing
Create Date: 2026-11-14

- prompt_templates：LLM 提示词模板版本化（同 key 单 active；无 active 时
  Provider 回退代码内置模板）；种子 = 当前 deepseek_provider 代码模板 v1
- approval_records：转正台账（演示→正式唯一出口，evidence_ref 必填）
- 三张规则表加 created_by（界面新建版本时记录操作人；夹具行 NULL）
- knowledge_documents 加 content（文档全文；存量演示文档按 chunk 顺序回填）
- ai_analysis_tasks 加 prompt_versions（执行时点生效模板版本，追溯用）
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011_admin_console"
down_revision: str | None = "0010_g10_report_publishing"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "prompt_templates",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("key", sa.String(60), nullable=False, index=True),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, index=True),
        sa.Column("is_demo", sa.Boolean(), nullable=False),
        sa.Column(
            "created_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True
        ),
        sa.Column(
            "activated_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True
        ),
        sa.Column("activated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.UniqueConstraint("key", "version", name="uq_prompt_templates_key_version"),
    )
    op.create_table(
        "approval_records",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("entity_type", sa.String(30), nullable=False),
        sa.Column("entity_code", sa.String(100), nullable=False),
        sa.Column("entity_version", sa.String(30), nullable=True),
        sa.Column("evidence_ref", sa.String(200), nullable=False),
        sa.Column("note", sa.String(1000), nullable=True),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_approval_records_entity",
        "approval_records",
        ["entity_type", "entity_code"],
    )

    op.add_column("state_rules", sa.Column("created_by", sa.Integer(), nullable=True))
    op.add_column("risk_rules", sa.Column("created_by", sa.Integer(), nullable=True))
    op.add_column(
        "intervention_rules", sa.Column("created_by", sa.Integer(), nullable=True)
    )
    op.add_column("knowledge_documents", sa.Column("content", sa.Text(), nullable=True))
    op.add_column(
        "ai_analysis_tasks", sa.Column("prompt_versions", sa.JSON(), nullable=True)
    )

    # 存量演示文档正文回填（按 chunk 序号拼接；G5 夹具文档即恢复全文）
    op.execute(
        "UPDATE knowledge_documents d SET content = COALESCE("
        "(SELECT string_agg(c.content, E'\\n' ORDER BY c.seq) "
        "FROM knowledge_chunks c WHERE c.document_id = d.id), '')"
    )

    # 种子：当前代码模板 → v1 active（此后 DB 为唯一事实源，代码模板降级为兜底）
    from app.ai.deepseek_provider import _SYSTEM_PROMPT
    from app.models.prompt_template import KEY_SYSTEM, KEY_USER, PLACEHOLDER

    bind = op.get_bind()
    bind.execute(
        sa.text(
            "INSERT INTO prompt_templates"
            " (key, content, version, status, is_demo, created_at)"
            " VALUES (:k, :c, 1, 'active', true, now())"
        ),
        [{"k": KEY_SYSTEM, "c": _SYSTEM_PROMPT}, {"k": KEY_USER, "c": PLACEHOLDER}],
    )


def downgrade() -> None:
    op.drop_column("ai_analysis_tasks", "prompt_versions")
    op.drop_column("knowledge_documents", "content")
    op.drop_column("intervention_rules", "created_by")
    op.drop_column("risk_rules", "created_by")
    op.drop_column("state_rules", "created_by")
    op.drop_index("ix_approval_records_entity", table_name="approval_records")
    op.drop_table("approval_records")
    op.drop_table("prompt_templates")
