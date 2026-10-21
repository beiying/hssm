"""G7：疾病风险 / 白名单风险规则五张表（类别/规则/执行留痕/结果/引用快照）

Revision ID: 0007_g7_risk
Revises: 0006_g6_ai
Create Date: 2026-10-21

- risk_definitions：白名单类别（code 唯一；trend_policy 为 D06 趋势口径
  预留，当前恒空不参与计算；插入演示夹具 3 类）
- risk_rules：条件 JSONB + action（等级两种 + 规则驱动拒答两种）+ 版本
  （沿 state_rules 模式；演示阈值纯编造）
- risk_rule_executions：一次计算的 input_snapshot/trace/result_summary
  全留痕（不可变，重算新增）
- risk_results：案例×类别最新结果，algorithm 与 doctor_final 分存
- risk_citations：引用全字段快照（照搬 G6 knowledge_citations 字段，
  对知识表不设外键——chunk 替换/删除不影响已生成引用）
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from app.rules.fixtures import risk_rules as fixtures

revision: str = "0007_g7_risk"
down_revision: str | None = "0006_g6_ai"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_definitions_table = sa.table(
    "risk_definitions",
    sa.column("id", sa.Integer),
    sa.column("code", sa.String),
    sa.column("name", sa.String),
    sa.column("system", sa.String),
    sa.column("description", sa.String),
    sa.column("version", sa.String),
    sa.column("is_demo", sa.Boolean),
    sa.column("status", sa.String),
)

_rules_table = sa.table(
    "risk_rules",
    sa.column("definition_id", sa.Integer),
    sa.column("code", sa.String),
    sa.column("name", sa.String),
    sa.column("condition", sa.JSON),
    sa.column("priority", sa.Integer),
    sa.column("exclusive_group", sa.String),
    sa.column("action", sa.String),
    sa.column("version", sa.String),
    sa.column("is_demo", sa.Boolean),
    sa.column("source", sa.String),
    sa.column("status", sa.String),
)


def upgrade() -> None:
    op.create_table(
        "risk_definitions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("code", sa.String(length=60), nullable=False, unique=True,
                  index=True),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("system", sa.String(length=20), nullable=False, index=True),
        sa.Column("description", sa.String(length=500), nullable=False),
        sa.Column("version", sa.String(length=30), nullable=False),
        # D06 预留：短/中期/长期趋势口径；本卡不实现计算
        sa.Column("trend_policy", sa.JSON(), nullable=True),
        sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("status", sa.String(length=20), nullable=False,
                  server_default="active", index=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False,
            server_default=sa.func.now(),
        ),
    )

    op.create_table(
        "risk_rules",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "definition_id", sa.Integer(), sa.ForeignKey("risk_definitions.id"),
            nullable=False, index=True,
        ),
        sa.Column("code", sa.String(length=60), nullable=False, index=True),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("condition", sa.JSON(), nullable=False),
        sa.Column("priority", sa.Integer(), nullable=False),
        sa.Column("exclusive_group", sa.String(length=60), nullable=True),
        # action：elevated/no_elevation/need_further_examination/need_doctor_review
        sa.Column("action", sa.String(length=40), nullable=False),
        sa.Column("version", sa.String(length=30), nullable=False),
        sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("source", sa.String(length=200), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False,
                  server_default="active", index=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("code", "version", name="uq_risk_rules_code_version"),
    )

    op.create_table(
        "risk_rule_executions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "case_id", sa.Integer(), sa.ForeignKey("analysis_cases.id"),
            nullable=False, index=True,
        ),
        sa.Column("rule_set_version", sa.String(length=100), nullable=False),
        sa.Column("input_snapshot", sa.JSON(), nullable=False),
        sa.Column("trace", sa.JSON(), nullable=False),
        sa.Column("result_summary", sa.JSON(), nullable=False),
        sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("calculated_by", sa.Integer(), sa.ForeignKey("users.id"),
                  nullable=False),
        sa.Column(
            "calculated_at", sa.DateTime(timezone=True), nullable=False,
            server_default=sa.func.now(),
        ),
    )

    op.create_table(
        "risk_results",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "case_id", sa.Integer(), sa.ForeignKey("analysis_cases.id"),
            nullable=False, index=True,
        ),
        sa.Column(
            "definition_id", sa.Integer(), sa.ForeignKey("risk_definitions.id"),
            nullable=False, index=True,
        ),
        sa.Column("status", sa.String(length=40), nullable=False),
        sa.Column("level", sa.String(length=20), nullable=True),
        sa.Column("reject_reason", sa.String(length=30), nullable=True),
        sa.Column("explanation", sa.Text(), nullable=True),
        sa.Column("hit_rule_codes", sa.JSON(), nullable=False),
        sa.Column(
            "execution_id", sa.Integer(),
            sa.ForeignKey("risk_rule_executions.id"), nullable=True,
        ),
        sa.Column("doctor_final_status", sa.String(length=40), nullable=True),
        sa.Column("doctor_final_level", sa.String(length=20), nullable=True),
        sa.Column("doctor_final_reason", sa.Text(), nullable=True),
        sa.Column("doctor_final_by", sa.Integer(), sa.ForeignKey("users.id"),
                  nullable=True),
        sa.Column("doctor_final_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("case_id", "definition_id",
                            name="uq_risk_results_case_def"),
    )

    op.create_table(
        "risk_citations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "risk_result_id", sa.Integer(), sa.ForeignKey("risk_results.id"),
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
            "created_at", sa.DateTime(timezone=True), nullable=False,
            server_default=sa.func.now(),
        ),
    )

    # D06 未交付：演示白名单与规则入库（is_demo=true，生产不可启用）。
    # 定义使用显式主键插入（规则按 code→id 映射引用），随后重置自增序列。
    op.bulk_insert(
        _definitions_table,
        [
            {
                "id": index,
                "code": d["code"],
                "name": d["name"],
                "system": d["system"],
                "description": d["description"],
                "version": fixtures.RULE_SET_VERSION,
                "is_demo": True,
                "status": "active",
            }
            for index, d in enumerate(fixtures.DEFINITIONS, start=1)
        ],
    )
    def_id_by_code = {
        d["code"]: index
        for index, d in enumerate(fixtures.DEFINITIONS, start=1)
    }
    op.bulk_insert(
        _rules_table,
        [
            {
                "definition_id": def_id_by_code[e["definition"]],
                "code": e["code"],
                "name": e["name"],
                "condition": {
                    "indicator": e["indicator"],
                    "operator": e["operator"],
                    "threshold": e["threshold"],
                },
                "priority": e["priority"],
                "exclusive_group": e["exclusive_group"],
                "action": e["action"],
                "version": fixtures.RULE_SET_VERSION,
                "is_demo": True,
                "source": fixtures.FIXTURE_SOURCE,
                "status": "active",
            }
            for e in fixtures.ENTRIES
        ],
    )

    conn = op.get_bind()
    for table in ("risk_definitions", "risk_rules"):
        conn.execute(
            sa.text(
                f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), "
                f"(SELECT COALESCE(MAX(id), 1) FROM {table}))"
            )
        )


def downgrade() -> None:
    op.drop_table("risk_citations")
    op.drop_table("risk_results")
    op.drop_table("risk_rule_executions")
    op.execute("DELETE FROM risk_rules")
    op.drop_table("risk_rules")
    op.execute("DELETE FROM risk_definitions")
    op.drop_table("risk_definitions")
