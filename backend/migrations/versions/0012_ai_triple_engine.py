"""AI-triple-engine：三引擎 AI 分析全链路数据层

Revision ID: 0012_ai_triple_engine
Revises: 0011_admin_console
Create Date: 2026-11-22

- ai_analysis_tasks 扩 9 列：analysis_type（存量回填 explanation）/
  input_snapshot / raw_state / raw_decision / raw_knowledge /
  score / score_formula_version / token_usage / stage
- 新表 ai_agent_steps：full_analysis agent 逐轮轨迹（thought/action/observation）
- 三张结果表（system_state_results / risk_results / intervention_results）
  各加 source（rule/ai）+ ai_task_id；system_state_results 补 is_demo
- 数据映射（等级两级扩四级）：risk_results.level 与 doctor_final_level
  旧值 elevated → high；intervention_rules.condition.match_level 同步映射
  （与结论词表对齐，干预 admin 试算依赖条件匹配）；risk_rules.action 历史
  行不动（引擎侧 elevated 别名归一 high，admin 界面旧词表继续可用）
- prompt_templates 灌三段六 key v1 active 种子（代码默认模板入库，
  DB 为唯一事实源；禁词与完整性校验留代码层不随模板可改）
- downgrade：结构回退 + high→elevated 尽力回映；low/moderate 无旧词对应，
  回映后残留新词表值（开发工具口径，如实登记，不承诺生产可用）
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0012_ai_triple_engine"
down_revision: str | None = "0011_admin_console"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_RESULT_TABLES = ("system_state_results", "risk_results", "intervention_results")


def upgrade() -> None:
    # ---- 任务表扩列（analysis_type 带 server_default 完成存量回填）
    op.add_column(
        "ai_analysis_tasks",
        sa.Column(
            "analysis_type", sa.String(20), nullable=False,
            server_default="explanation",
        ),
    )
    op.create_index(
        "ix_ai_analysis_tasks_analysis_type",
        "ai_analysis_tasks",
        ["analysis_type"],
    )
    for col, col_type in (
        ("input_snapshot", sa.JSON()),
        ("raw_state", sa.JSON()),
        ("raw_decision", sa.JSON()),
        ("raw_knowledge", sa.JSON()),
        ("token_usage", sa.JSON()),
    ):
        op.add_column("ai_analysis_tasks", sa.Column(col, col_type, nullable=True))
    op.add_column(
        "ai_analysis_tasks", sa.Column("score", sa.Integer(), nullable=True)
    )
    op.add_column(
        "ai_analysis_tasks",
        sa.Column("score_formula_version", sa.String(30), nullable=True),
    )
    op.add_column(
        "ai_analysis_tasks", sa.Column("stage", sa.String(20), nullable=True)
    )

    # ---- agent 轨迹新表
    op.create_table(
        "ai_agent_steps",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "task_id",
            sa.Integer(),
            sa.ForeignKey("ai_analysis_tasks.id"),
            nullable=False,
            index=True,
        ),
        sa.Column("stage", sa.String(20), nullable=False),
        sa.Column("turn", sa.Integer(), nullable=False),
        sa.Column("thought", sa.Text(), nullable=True),
        sa.Column("action", sa.Text(), nullable=True),
        sa.Column("observation", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )

    # ---- 三张结果表：source + ai_task_id（+ system_state_results 补 is_demo）
    for table in _RESULT_TABLES:
        op.add_column(
            table,
            sa.Column(
                "source", sa.String(20), nullable=False, server_default="rule"
            ),
        )
        op.add_column(
            table,
            sa.Column(
                "ai_task_id",
                sa.Integer(),
                sa.ForeignKey("ai_analysis_tasks.id"),
                nullable=True,
            ),
        )
    op.add_column(
        "system_state_results",
        sa.Column(
            "is_demo", sa.Boolean(), nullable=False, server_default=sa.true()
        ),
    )

    # ---- 数据映射：等级旧值 elevated → high（结论双列 + 干预条件）
    op.execute(
        "UPDATE risk_results SET level = 'high' WHERE level = 'elevated'"
    )
    op.execute(
        "UPDATE risk_results SET doctor_final_level = 'high'"
        " WHERE doctor_final_level = 'elevated'"
    )
    op.execute(
        "UPDATE intervention_rules SET condition ="
        " jsonb_set(condition::jsonb, '{match_level}', '\"high\"'::jsonb)::json"
        " WHERE condition->>'match_level' = 'elevated'"
    )

    # ---- 种子：三段六 key v1 active（沿 0011 deepseek 模板先例）
    from app.ai.prompts import FULL_PROMPTS_V1  # 2026-12-02：v1 文本冻结（卡 A 升 v2 后改名），种子内容逐字不变

    bind = op.get_bind()
    bind.execute(
        sa.text(
            "INSERT INTO prompt_templates"
            " (key, content, version, status, is_demo, created_at)"
            " VALUES (:k, :c, 1, 'active', true, now())"
        ),
        [{"k": k, "c": c} for k, c in FULL_PROMPTS_V1.items()],
    )


def downgrade() -> None:
    # ---- 种子移除（仅本迁移灌入的六 key v1）
    from app.ai.prompts import FULL_PROMPTS_V1  # 2026-12-02：v1 文本冻结（卡 A 升 v2 后改名），种子内容逐字不变

    bind = op.get_bind()
    bind.execute(
        sa.text(
            "DELETE FROM prompt_templates"
            " WHERE key = ANY(:keys) AND version = 1"
        ),
        {"keys": list(FULL_PROMPTS_V1)},
    )

    # ---- 数据回映（尽力口径）：high → elevated；low/moderate 无旧词对应，
    # 回映后残留新词表值——downgrade 仅为开发工具，不承诺生产可用
    op.execute(
        "UPDATE risk_results SET level = 'elevated' WHERE level = 'high'"
    )
    op.execute(
        "UPDATE risk_results SET doctor_final_level = 'elevated'"
        " WHERE doctor_final_level = 'high'"
    )
    op.execute(
        "UPDATE intervention_rules SET condition ="
        " jsonb_set(condition::jsonb, '{match_level}',"
        " '\"elevated\"'::jsonb)::json"
        " WHERE condition->>'match_level' = 'high'"
    )

    op.drop_column("system_state_results", "is_demo")
    for table in _RESULT_TABLES:
        op.drop_column(table, "ai_task_id")
        op.drop_column(table, "source")

    op.drop_table("ai_agent_steps")
    op.drop_column("ai_analysis_tasks", "stage")
    op.drop_column("ai_analysis_tasks", "score_formula_version")
    op.drop_column("ai_analysis_tasks", "score")
    for col in ("token_usage", "raw_knowledge", "raw_decision", "raw_state",
                "input_snapshot"):
        op.drop_column("ai_analysis_tasks", col)
    op.drop_index(
        "ix_ai_analysis_tasks_analysis_type", table_name="ai_analysis_tasks"
    )
    op.drop_column("ai_analysis_tasks", "analysis_type")
