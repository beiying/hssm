"""迁移 0012（AI-triple-engine）：结构扩展 + elevated→high 数据映射 +
Prompt 三段种子 + 升降级（独立 schema 真实执行 alembic 全链路验证）。

主测试库经 conftest 已升到 head（结构隐式覆盖）；本文件补齐：
- 存量旧词表数据（elevated）在 0012 升级时的映射正确性
- downgrade 结构回退与 high→elevated 尽力回映（开发工具口径）
- 种子三组六 key 与代码默认模板一致
"""
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config as AlembicConfig

from app.core.config import get_settings

SCHEMA = "hssm_test_mig0012"
_BACKEND = Path(__file__).resolve().parent.parent

# 三段 × (system/user) 六 key（与 app/ai/prompts.py 常量一一对应）
EXPECTED_PROMPT_KEYS = (
    "full_analysis_state_system",
    "full_analysis_state_user",
    "full_analysis_decision_system",
    "full_analysis_decision_user",
    "full_analysis_knowledge_system",
    "full_analysis_knowledge_user",
)


def _cfg() -> AlembicConfig:
    cfg = AlembicConfig(str(_BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(_BACKEND / "migrations"))
    return cfg


@pytest.fixture()
def mig_schema(monkeypatch):
    """独立 schema：替换 DB_SCHEMA 后真实跑 alembic；结束恢复 settings 并清理。"""
    from app.db.base import engine as app_engine

    with app_engine.connect() as conn:
        conn.execute(sa.text(f'DROP SCHEMA IF EXISTS "{SCHEMA}" CASCADE'))
        conn.execute(sa.text(f'CREATE SCHEMA "{SCHEMA}"'))
        conn.commit()
    monkeypatch.setenv("DB_SCHEMA", SCHEMA)
    get_settings.cache_clear()
    try:
        yield
    finally:
        # 先还原 env 再清缓存，避免缓存里残留隔离 schema 指向
        monkeypatch.undo()
        get_settings.cache_clear()
        with app_engine.connect() as conn:
            conn.execute(sa.text(f'DROP SCHEMA IF EXISTS "{SCHEMA}" CASCADE'))
            conn.commit()


def _connect_schema():
    """直连迁移 schema（插数与断言共用；public 兜底解析 pgvector 类型）。

    begin 事务块：写路径退出即提交（connect 的 with 块退出是回滚，种子会被吞）。
    """
    from contextlib import contextmanager

    url = get_settings().database_url
    eng = sa.create_engine(
        url, connect_args={"options": f"-csearch_path={SCHEMA},public"}
    )

    @contextmanager
    def _cm():
        try:
            with eng.begin() as c:
                yield c
        finally:
            eng.dispose()

    return _cm()


def _seed_legacy_rows() -> None:
    """在 0011 时点铺旧词表存量数据：elevated 等级行 + 干预条件 + 旧 AI 任务。

    迁移链自带规则夹具种子（0007/0008 灌 risk/intervention 表），故用
    900001 高位 id 与 MIG- 前缀 code 避让。
    """
    with _connect_schema() as c:
        for sql in (
            "INSERT INTO users (id, username, display_name, password_hash, role,"
            " is_active) VALUES (900001, 'mig_u', '迁移测试', 'x', 'doctor', true)",
            "INSERT INTO customers (id, name, created_by)"
            " VALUES (900001, '迁移客户', 900001)",
            "INSERT INTO analysis_cases (id, customer_id, name, case_date, status,"
            " created_by) VALUES (900001, 900001, '迁移案例', '2026-01-01',"
            " 'created', 900001)",
            "INSERT INTO risk_definitions (id, code, name, system, description,"
            " version, is_demo, status)"
            " VALUES (900001, 'MIG-DLP', '血脂异常(迁移)', 'vascular', '演示',"
            " 'demo-1', true, 'active')",
            "INSERT INTO risk_results (case_id, definition_id, status, level,"
            " doctor_final_level, hit_rule_codes, is_demo)"
            " VALUES (900001, 900001, 'assessed', 'elevated', 'elevated', '[]',"
            " true)",
            "INSERT INTO intervention_definitions (id, code, category, name,"
            " description, version, is_demo, status)"
            " VALUES (900001, 'MIG-IVD-NUT', 'nutrition', '演示定义(迁移)', 'd',"
            " 'demo-1', true, 'active')",
            "INSERT INTO intervention_rules (definition_id, code, name, condition,"
            " priority_label, version, is_demo, source, status)"
            " VALUES (900001, 'MIG-IV-NUT-1', '演示规则(迁移)',"
            " '{\"source\":\"risk\",\"code\":\"MIG-DLP\","
            "\"match_status\":\"assessed\","
            "\"match_level\":\"elevated\"}', 'recommended', 'demo-1', true,"
            " 'fixture', 'active')",
            "INSERT INTO ai_analysis_tasks (id, case_id, status, model_version,"
            " triggered_by, is_demo)"
            " VALUES (900001, 900001, 'succeeded', 'legacy-model', 900001, true)",
        ):
            c.execute(sa.text(sql))


def _columns(c, table: str) -> set[str]:
    return {
        row[0]
        for row in c.execute(
            sa.text(
                "SELECT column_name FROM information_schema.columns"
                " WHERE table_schema = :s AND table_name = :t"
            ),
            {"s": SCHEMA, "t": table},
        )
    }


def _tables(c) -> set[str]:
    return {
        row[0]
        for row in c.execute(
            sa.text(
                "SELECT table_name FROM information_schema.tables"
                " WHERE table_schema = :s"
            ),
            {"s": SCHEMA},
        )
    }


def test_upgrade_0012_structure_mapping_and_seeds(mig_schema):
    command.upgrade(_cfg(), "0011_admin_console")
    _seed_legacy_rows()
    command.upgrade(_cfg(), "head")

    with _connect_schema() as c:
        # 结构：任务表 9 列
        task_cols = _columns(c, "ai_analysis_tasks")
        assert {
            "analysis_type", "input_snapshot", "raw_state", "raw_decision",
            "raw_knowledge", "score", "score_formula_version", "token_usage",
            "stage",
        } <= task_cols
        # 结构：新表 ai_agent_steps
        assert "ai_agent_steps" in _tables(c)
        assert {"task_id", "stage", "turn", "thought", "action", "observation"} <= _columns(
            c, "ai_agent_steps"
        )
        # 结构：三张结果表 +source/+ai_task_id；system_state_results 补 is_demo
        assert {"source", "ai_task_id", "is_demo"} <= _columns(
            c, "system_state_results"
        )
        assert {"source", "ai_task_id"} <= _columns(c, "risk_results")
        assert {"source", "ai_task_id"} <= _columns(c, "intervention_results")

        # 数据映射：risk_results 双列 elevated → high
        row = c.execute(
            sa.text("SELECT level, doctor_final_level FROM risk_results")
        ).fetchone()
        assert tuple(row) == ("high", "high")
        # 数据映射：干预条件 match_level elevated → high（与结论词表对齐）
        cond = c.execute(
            sa.text("SELECT condition->>'match_level' FROM intervention_rules")
        ).fetchone()
        assert cond[0] == "high"
        # 回填：存量任务 analysis_type = explanation
        atype = c.execute(
            sa.text(
                "SELECT analysis_type FROM ai_analysis_tasks WHERE id = 900001"
            )
        ).fetchone()
        assert atype[0] == "explanation"

        # 种子：三段六 key v1（代码默认模板入库，DB 为唯一事实源）。head 已含 0014：三个
        # *_system key 的 v1 转 retired、active 为 v2——此处只断言 v1 行存在，
        # v1 / v2 状态往返归 test_migration_0014
        seeded = {
            row[0]
            for row in c.execute(
                sa.text("SELECT key FROM prompt_templates WHERE version = 1")
            )
        }
        assert set(EXPECTED_PROMPT_KEYS) <= seeded


def test_downgrade_0012_drops_structure_and_reverts_mapping(mig_schema):
    command.upgrade(_cfg(), "0011_admin_console")
    _seed_legacy_rows()
    command.upgrade(_cfg(), "head")
    command.downgrade(_cfg(), "0011_admin_console")

    with _connect_schema() as c:
        tables = _tables(c)
        assert "ai_agent_steps" not in tables
        task_cols = _columns(c, "ai_analysis_tasks")
        assert "analysis_type" not in task_cols
        assert "raw_state" not in task_cols
        assert "score" not in task_cols
        # 回映：high → elevated（尽力口径；low/moderate 无旧词对应，见迁移注释）
        row = c.execute(
            sa.text("SELECT level FROM risk_results")
        ).fetchone()
        assert row[0] == "elevated"
        # 种子六 key 随回滚移除（旧两 key 保留）
        keys = {
            row[0]
            for row in c.execute(sa.text("SELECT key FROM prompt_templates"))
        }
        assert not (set(EXPECTED_PROMPT_KEYS) & keys)
