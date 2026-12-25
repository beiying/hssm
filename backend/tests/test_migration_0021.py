"""迁移 0021：runtime_settings 表 + 任务检索参数快照列。"""
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config as AlembicConfig

from app.core.config import get_settings

SCHEMA = "hssm_test_mig0021"
_BACKEND = Path(__file__).resolve().parent.parent


def _cfg() -> AlembicConfig:
    cfg = AlembicConfig(str(_BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(_BACKEND / "migrations"))
    return cfg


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


@pytest.fixture()
def mig_schema(monkeypatch):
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


def test_migration_0021_upgrade_and_downgrade(mig_schema):
    cfg = _cfg()
    command.upgrade(cfg, "0020_report_indicator_aliases")
    with _connect_schema() as c:
        assert "runtime_settings" not in _tables(c)
        assert "knowledge_top_k" not in _columns(c, "ai_analysis_tasks")
        assert "knowledge_min_score" not in _columns(c, "ai_analysis_tasks")

    command.upgrade(cfg, "0021_runtime_ai_settings")
    with _connect_schema() as c:
        assert "runtime_settings" in _tables(c)
        assert {"key", "value", "updated_by", "updated_at"} <= _columns(
            c, "runtime_settings"
        )
        cols = _columns(c, "ai_analysis_tasks")
        assert "knowledge_top_k" in cols
        assert "knowledge_min_score" in cols

    command.downgrade(cfg, "0020_report_indicator_aliases")
    with _connect_schema() as c:
        assert "runtime_settings" not in _tables(c)
        assert "knowledge_top_k" not in _columns(c, "ai_analysis_tasks")
        assert "knowledge_min_score" not in _columns(c, "ai_analysis_tasks")
