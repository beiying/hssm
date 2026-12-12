"""迁移 0016（证据等级字段退役，用户 2026-12-10 拍板「整体退役」）。

独立 schema 真实执行 alembic：upgrade 删除 4 张表的 evidence_level 列
（knowledge_documents / knowledge_citations / state_citations / risk_citations）；
downgrade 以可空列加回（历史取值不可恢复，如实登记）。
"""
from contextlib import contextmanager
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config as AlembicConfig

from app.core.config import get_settings

SCHEMA = "hssm_test_mig0016"
_BACKEND = Path(__file__).resolve().parent.parent

TABLES = (
    "knowledge_documents",
    "knowledge_citations",
    "state_citations",
    "risk_citations",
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
        monkeypatch.undo()
        get_settings.cache_clear()
        with app_engine.connect() as conn:
            conn.execute(sa.text(f'DROP SCHEMA IF EXISTS "{SCHEMA}" CASCADE'))
            conn.commit()


def _connect_schema():
    """直连迁移 schema（public 兜底解析 pgvector 类型）；begin 事务块退出即提交。"""
    url = get_settings().database_url
    eng = sa.create_engine(url, connect_args={"options": f"-csearch_path={SCHEMA},public"})

    @contextmanager
    def _cm():
        try:
            with eng.begin() as c:
                yield c
        finally:
            eng.dispose()

    return _cm()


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


def test_upgrade_0016_drops_evidence_level_everywhere(mig_schema):
    command.upgrade(_cfg(), "0015_ocr_task_selection")
    with _connect_schema() as c:
        for table in TABLES:
            assert "evidence_level" in _columns(c, table)

    command.upgrade(_cfg(), "head")

    with _connect_schema() as c:
        for table in TABLES:
            assert "evidence_level" not in _columns(c, table)
        # 其余引用元数据列不受影响（引用仍可溯源）
        cite_cols = _columns(c, "knowledge_citations")
        assert {"title", "version", "page", "section", "quote", "kind", "is_demo"} <= cite_cols


def test_downgrade_0016_restores_columns(mig_schema):
    command.upgrade(_cfg(), "head")
    command.downgrade(_cfg(), "0015_ocr_task_selection")
    with _connect_schema() as c:
        for table in TABLES:
            assert "evidence_level" in _columns(c, table)
    command.upgrade(_cfg(), "head")  # 复位，不影响其他用例
