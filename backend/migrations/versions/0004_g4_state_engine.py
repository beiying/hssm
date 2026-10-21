"""G4：State 规则引擎三张表（规则/执行留痕/系统结果）

Revision ID: 0004_g4_state
Revises: 0003_g3_indicators
Create Date: 2026-10-20

- state_rules：条件 JSONB + 版本 + is_demo（D04 未交付，插入演示夹具 20 条）
- state_rule_executions：一次计算的 input_snapshot/trace/result_summary 全留痕
- system_state_results：案例×系统最新结果，algorithm 与 doctor_final 分存
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from app.rules.fixtures import state_rules as fixtures

revision: str = "0004_g4_state"
down_revision: str | None = "0003_g3_indicators"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_rules_table = sa.table(
    "state_rules",
    sa.column("code", sa.String),
    sa.column("system", sa.String),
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
        "state_rules",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("code", sa.String(length=60), nullable=False, index=True),
        sa.Column("system", sa.String(length=20), nullable=False, index=True),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("condition", sa.JSON(), nullable=False),
        sa.Column("priority", sa.Integer(), nullable=False),
        sa.Column("exclusive_group", sa.String(length=60), nullable=True),
        sa.Column("action", sa.String(length=20), nullable=False),
        sa.Column("version", sa.String(length=30), nullable=False),
        sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("source", sa.String(length=200), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="active"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("code", "version", name="uq_state_rules_code_version"),
    )

    op.create_table(
        "state_rule_executions",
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
        sa.Column("calculated_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column(
            "calculated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )

    op.create_table(
        "system_state_results",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "case_id", sa.Integer(), sa.ForeignKey("analysis_cases.id"),
            nullable=False, index=True,
        ),
        sa.Column("system", sa.String(length=20), nullable=False),
        sa.Column("algorithm_state", sa.String(length=20), nullable=True),
        sa.Column("unassessed_reason", sa.String(length=30), nullable=True),
        sa.Column("hit_rule_codes", sa.JSON(), nullable=False),
        sa.Column(
            "execution_id", sa.Integer(),
            sa.ForeignKey("state_rule_executions.id"), nullable=True,
        ),
        sa.Column("doctor_final_state", sa.String(length=20), nullable=True),
        sa.Column("doctor_final_reason", sa.Text(), nullable=True),
        sa.Column("doctor_final_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("doctor_final_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("case_id", "system", name="uq_system_state_case_system"),
    )

    # D04 未交付：演示规则入库（is_demo=true，生产不可启用）
    op.bulk_insert(
        _rules_table,
        [
            {
                "code": e["code"],
                "system": e["system"],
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


def downgrade() -> None:
    op.drop_table("system_state_results")
    op.drop_table("state_rule_executions")
    op.execute("DELETE FROM state_rules")
    op.drop_table("state_rules")
