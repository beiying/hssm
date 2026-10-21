"""G8：五类干预 / 复查建议 / 商品映射空表（七张表）

Revision ID: 0008_g8_intervention
Revises: 0007_g7_risk
Create Date: 2026-10-21

- intervention_definitions：干预条目（category 五类枚举；演示夹具
  临床 2 / 生活方式 4 / 营养 2，物理修复与精准抗衰零条目）
- intervention_rules：condition/contraindication 同构 JSONB +
  priority_label 业务命名 + require_review + conflicts（沿 state_rules 模式）
- intervention_rule_executions：一次计算的 input_snapshot（State+Risk
  结构化结论摘要）/trace/result_summary 全留痕（不可变，重算新增）
- intervention_results：案例×类别最新结果，algorithm 与 doctor_final 分存
- review_recommendations：复查建议结果行（period_demo 演示示意，随计算重建）
- product_services + product_service_mappings：商品/服务映射**空表**
  （D08 未交付，结构就位零数据；映射仅可关联医生已确认建议）
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from app.rules.fixtures import intervention_rules as fixtures

revision: str = "0008_g8_intervention"
down_revision: str | None = "0007_g7_risk"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_definitions_table = sa.table(
    "intervention_definitions",
    sa.column("id", sa.Integer),
    sa.column("code", sa.String),
    sa.column("category", sa.String),
    sa.column("name", sa.String),
    sa.column("description", sa.String),
    sa.column("version", sa.String),
    sa.column("is_demo", sa.Boolean),
    sa.column("status", sa.String),
)

_rules_table = sa.table(
    "intervention_rules",
    sa.column("definition_id", sa.Integer),
    sa.column("code", sa.String),
    sa.column("name", sa.String),
    sa.column("condition", sa.JSON),
    sa.column("contraindication", sa.JSON),
    sa.column("priority_label", sa.String),
    sa.column("require_review", sa.Boolean),
    sa.column("conflicts", sa.JSON),
    sa.column("version", sa.String),
    sa.column("is_demo", sa.Boolean),
    sa.column("source", sa.String),
    sa.column("status", sa.String),
)


def upgrade() -> None:
    op.create_table(
        "intervention_definitions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("code", sa.String(length=60), nullable=False, unique=True,
                  index=True),
        sa.Column("category", sa.String(length=30), nullable=False, index=True),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.String(length=500), nullable=False),
        sa.Column("version", sa.String(length=30), nullable=False),
        sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("status", sa.String(length=20), nullable=False,
                  server_default="active", index=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False,
            server_default=sa.func.now(),
        ),
    )

    op.create_table(
        "intervention_rules",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "definition_id", sa.Integer(),
            sa.ForeignKey("intervention_definitions.id"),
            nullable=False, index=True,
        ),
        sa.Column("code", sa.String(length=60), nullable=False, index=True),
        sa.Column("name", sa.String(length=200), nullable=False),
        # condition/contraindication 同构：source=state|risk 的结构化结论条件
        sa.Column("condition", sa.JSON(), nullable=False),
        sa.Column("contraindication", sa.JSON(), nullable=True),
        sa.Column("priority_label", sa.String(length=20), nullable=False),
        sa.Column("require_review", sa.Boolean(), nullable=False,
                  server_default=sa.false()),
        sa.Column("conflicts", sa.JSON(), nullable=True),
        sa.Column("version", sa.String(length=30), nullable=False),
        sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("source", sa.String(length=200), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False,
                  server_default="active", index=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("code", "version",
                            name="uq_intervention_rules_code_version"),
    )

    op.create_table(
        "intervention_rule_executions",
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
        "intervention_results",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "case_id", sa.Integer(), sa.ForeignKey("analysis_cases.id"),
            nullable=False, index=True,
        ),
        sa.Column("category", sa.String(length=30), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("empty_reason", sa.String(length=40), nullable=True),
        sa.Column("items", sa.JSON(), nullable=False),
        sa.Column(
            "execution_id", sa.Integer(),
            sa.ForeignKey("intervention_rule_executions.id"), nullable=True,
        ),
        sa.Column("doctor_final_status", sa.String(length=20), nullable=True),
        sa.Column("doctor_final_reason", sa.Text(), nullable=True),
        sa.Column("doctor_final_by", sa.Integer(), sa.ForeignKey("users.id"),
                  nullable=True),
        sa.Column("doctor_final_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("case_id", "category",
                            name="uq_intervention_results_case_category"),
    )

    op.create_table(
        "review_recommendations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "case_id", sa.Integer(), sa.ForeignKey("analysis_cases.id"),
            nullable=False, index=True,
        ),
        sa.Column("code", sa.String(length=60), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("priority_label", sa.String(length=20), nullable=False),
        sa.Column("period_demo", sa.String(length=200), nullable=False),
        sa.Column("related_ref", sa.String(length=60), nullable=False),
        sa.Column("rule_version", sa.String(length=30), nullable=False),
        sa.Column(
            "execution_id", sa.Integer(),
            sa.ForeignKey("intervention_rule_executions.id"),
            nullable=False, index=True,
        ),
        sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False,
            server_default=sa.func.now(),
        ),
    )

    op.create_table(
        "product_services",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("category", sa.String(length=30), nullable=False, index=True),
        sa.Column("description", sa.String(length=500), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False,
                  server_default="active", index=True),
        sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False,
            server_default=sa.func.now(),
        ),
    )

    op.create_table(
        "product_service_mappings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "product_id", sa.Integer(), sa.ForeignKey("product_services.id"),
            nullable=False, index=True,
        ),
        sa.Column(
            "intervention_result_id", sa.Integer(),
            sa.ForeignKey("intervention_results.id"), nullable=True, index=True,
        ),
        sa.Column("status", sa.String(length=20), nullable=False,
                  server_default="active"),
        sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id"),
                  nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False,
            server_default=sa.func.now(),
        ),
    )

    # D07 未交付：演示干预条目与规则入库（is_demo=true，生产不可启用）。
    # 物理修复/精准抗衰零条目（无批准白名单，空态为唯一合法输出）。
    # 复查规则不入库：随代码夹具驱动（period_demo 演示示意，D07 转正时
    # 与干预规则一并入库替换）。
    op.bulk_insert(
        _definitions_table,
        [
            {
                "id": index,
                "code": d["code"],
                "category": d["category"],
                "name": d["name"],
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
                "condition": e["condition"],
                "contraindication": e.get("contraindication"),
                "priority_label": e["priority_label"],
                "require_review": e["require_review"],
                "conflicts": e.get("conflicts"),
                "version": fixtures.RULE_SET_VERSION,
                "is_demo": True,
                "source": fixtures.FIXTURE_SOURCE,
                "status": "active",
            }
            for e in fixtures.ENTRIES
        ],
    )

    conn = op.get_bind()
    # bulk_insert 对 JSON 列的 None 会落为 JSON null（非 SQL NULL），
    # 显式归位为 SQL NULL，保证 IS NULL 语义正确（禁忌/冲突未声明即 NULL）
    conn.execute(sa.text(
        "UPDATE intervention_rules SET contraindication = NULL "
        "WHERE contraindication::text = 'null'"
    ))
    conn.execute(sa.text(
        "UPDATE intervention_rules SET conflicts = NULL "
        "WHERE conflicts::text = 'null'"
    ))
    for table in ("intervention_definitions", "intervention_rules"):
        conn.execute(
            sa.text(
                f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), "
                f"(SELECT COALESCE(MAX(id), 1) FROM {table}))"
            )
        )


def downgrade() -> None:
    op.drop_table("product_service_mappings")
    op.drop_table("product_services")
    op.drop_table("review_recommendations")
    op.drop_table("intervention_results")
    op.drop_table("intervention_rule_executions")
    op.execute("DELETE FROM intervention_rules")
    op.drop_table("intervention_rules")
    op.execute("DELETE FROM intervention_definitions")
    op.drop_table("intervention_definitions")
