"""迁移 0013（Knowledge-embedding）：knowledge_documents.embedding_provider 列
（NOT NULL DEFAULT 'local_hash'，存量回填）+ 升降级（独立 schema 真实执行 alembic）。"""
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config as AlembicConfig

from app.core.config import get_settings

SCHEMA = "hssm_test_mig0013"
_BACKEND = Path(__file__).resolve().parent.parent


def _cfg() -> AlembicConfig:
    cfg = AlembicConfig(str(_BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(_BACKEND / "migrations"))
    return cfg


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


def _column_default(c) -> str | None:
    return c.execute(
        sa.text(
            "SELECT column_default FROM information_schema.columns"
            " WHERE table_schema = :s AND table_name = 'knowledge_documents'"
            " AND column_name = 'embedding_provider'"
        ),
        {"s": SCHEMA},
    ).scalar_one()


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


def test_upgrade_0013_adds_provider_column_and_backfills(mig_schema):
    command.upgrade(_cfg(), "0012_ai_triple_engine")
    with _connect_schema() as c:
        assert "embedding_provider" not in _columns(c, "knowledge_documents")
        # 0012 时点插入一篇「旧」文档（无该列）+ 一块，验证升级后被回填
        c.execute(
            sa.text(
                "INSERT INTO knowledge_documents (id, title, source_type, source_name,"
                " version, system, evidence_level, status, is_demo, content)"
                " VALUES (900001, '迁移前文档', 'manual', '迁移测试', '1', 'metabolic',"
                " 'demo-a', 'active', true, '正文')"
            )
        )

    command.upgrade(_cfg(), "head")

    with _connect_schema() as c:
        assert "embedding_provider" in _columns(c, "knowledge_documents")
        assert _column_default(c) == "'local_hash'::character varying"
        providers = {
            row[0]
            for row in c.execute(sa.text("SELECT embedding_provider FROM knowledge_documents"))
        }
        assert providers == {"local_hash"}  # 夹具 12 篇 + 迁移前文档全部回填
        nullable = c.execute(
            sa.text(
                "SELECT is_nullable FROM information_schema.columns"
                " WHERE table_schema = :s AND table_name = 'knowledge_documents'"
                " AND column_name = 'embedding_provider'"
            ),
            {"s": SCHEMA},
        ).scalar_one()
        assert nullable == "NO"


def test_downgrade_0013_drops_column(mig_schema):
    command.upgrade(_cfg(), "head")
    command.downgrade(_cfg(), "0012_ai_triple_engine")
    with _connect_schema() as c:
        assert "embedding_provider" not in _columns(c, "knowledge_documents")
        # 文档与块数据保留（只删列）
        count = c.execute(sa.text("SELECT count(*) FROM knowledge_documents")).scalar_one()
        assert count >= 12
