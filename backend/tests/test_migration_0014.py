"""迁移 0014（Knowledge-evidence-mode 卡 A 批 1）：知识库依据模式数据层。

独立 schema 真实执行 alembic：knowledge_documents.doc_kind /
ai_analysis_tasks.evidence_mode / knowledge_citations.kind / risk_citations.kind
（NOT NULL + 服务端默认，存量回填）、intervention_results.citations JSON、
新表 state_citations（同构 knowledge_citations，FK → system_state_results）。
"""
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config as AlembicConfig

from app.core.config import get_settings

SCHEMA = "hssm_test_mig0014"
_BACKEND = Path(__file__).resolve().parent.parent

CITATION_COLUMNS = {
    "id", "state_result_id", "source_id", "document_id", "chunk_id", "title",
    "source_type", "version", "page", "section", "quote", "evidence_level",
    "kind", "is_demo", "created_at",
}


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


def _column_meta(c, table: str, column: str) -> tuple[str | None, str | None]:
    """返回 (column_default, is_nullable)。"""
    row = c.execute(
        sa.text(
            "SELECT column_default, is_nullable FROM information_schema.columns"
            " WHERE table_schema = :s AND table_name = :t AND column_name = :c"
        ),
        {"s": SCHEMA, "t": table, "c": column},
    ).one()
    return row[0], row[1]


def _fk_target(c, table: str, column: str) -> str | None:
    """列所指向外键目标表（经 SQLAlchemy inspector 反射；search_path 已指向测试 schema）。"""
    for fk in sa.inspect(c).get_foreign_keys(table):
        if column in fk["constrained_columns"]:
            return str(fk["referred_table"])
    return None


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


def test_upgrade_0014_adds_evidence_columns_and_backfills(mig_schema):
    command.upgrade(_cfg(), "0013_embedding_provider")
    with _connect_schema() as c:
        assert "doc_kind" not in _columns(c, "knowledge_documents")
        assert "evidence_mode" not in _columns(c, "ai_analysis_tasks")
        assert "state_citations" not in {
            r[0] for r in c.execute(
                sa.text("SELECT table_name FROM information_schema.tables WHERE table_schema = :s"),
                {"s": SCHEMA},
            )
        }
        # 0013 时点插入一篇「旧」文档，验证升级后 doc_kind 被回填
        c.execute(
            sa.text(
                "INSERT INTO knowledge_documents (id, title, source_type, source_name,"
                " version, system, evidence_level, status, is_demo, content)"
                " VALUES (900101, '迁移前文档', 'manual', '迁移测试', '1', 'metabolic',"
                " 'demo-a', 'active', true, '正文')"
            )
        )

    command.upgrade(_cfg(), "head")

    with _connect_schema() as c:
        # ---- 新列：NOT NULL + 服务端默认（Postgres 加列即回填存量）
        for table, column, default in (
            ("knowledge_documents", "doc_kind", "'literature'::character varying"),
            ("ai_analysis_tasks", "evidence_mode", "'rule_corpus'::character varying"),
            ("knowledge_citations", "kind", "'literature'::character varying"),
            ("risk_citations", "kind", "'literature'::character varying"),
        ):
            col_default, nullable = _column_meta(c, table, column)
            assert col_default == default, (table, column)
            assert nullable == "NO", (table, column)
        # ---- 存量文档回填 literature（夹具 12 篇 + 迁移前文档）
        kinds = {
            row[0]
            for row in c.execute(sa.text("SELECT doc_kind FROM knowledge_documents"))
        }
        assert kinds == {"literature"}
        # ---- intervention_results.citations：可空 JSON
        assert "citations" in _columns(c, "intervention_results")
        _, nullable = _column_meta(c, "intervention_results", "citations")
        assert nullable == "YES"
        # ---- 新表 state_citations：同构 knowledge_citations + kind，FK → system_state_results
        assert _columns(c, "state_citations") == CITATION_COLUMNS
        assert _fk_target(c, "state_citations", "state_result_id").endswith(
            "system_state_results"
        )
        # 对齐参照：knowledge_citations 快照字段集（除外键列名外一致）
        knowledge_cols = _columns(c, "knowledge_citations") - {"explanation_id"}
        assert _columns(c, "state_citations") - {"state_result_id"} == knowledge_cols
        # ---- Prompt v2 种子（批 3）：三 *_system key v2 active is_demo=false（正式，用户 12-01
        #      拍板纳入「上传即正式」）、v1 retired 仍 is_demo=true；v2 内容 = 代码默认
        from app.ai import prompts as code_prompts

        for key, code_text in code_prompts.FULL_SYSTEM_PROMPTS.items():
            rows = {
                version: (status, is_demo, content)
                for version, status, is_demo, content in c.execute(
                    sa.text("SELECT version, status, is_demo, content FROM prompt_templates"
                            " WHERE key = :k ORDER BY version"),
                    {"k": key},
                )
            }
            assert set(rows) == {1, 2}, key
            assert rows[1] == ("retired", True, code_prompts.FULL_PROMPTS_V1[key])
            assert rows[2] == ("active", False, code_text)
        # 三个 *_user key 不发 v2
        user_versions = {
            r[0] for r in c.execute(
                sa.text("SELECT DISTINCT version FROM prompt_templates"
                        " WHERE key LIKE 'full_analysis_%_user'")
            )
        }
        assert user_versions == {1}


def test_downgrade_0014_drops_columns_and_table(mig_schema):
    # 显式升到 0014 而非 head：head 随后续迁移（0015 勾选列）前进，版本断言须稳定
    command.upgrade(_cfg(), "0014_knowledge_evidence")
    with _connect_schema() as c:
        # 先证明升到的就是 0014 且新列 / 新表已就位（否则降级断言是空操作的假绿）
        version = c.execute(sa.text("SELECT version_num FROM alembic_version")).scalar_one()
        assert version == "0014_knowledge_evidence"
        assert "doc_kind" in _columns(c, "knowledge_documents")
        assert "state_result_id" in _columns(c, "state_citations")
    command.downgrade(_cfg(), "0013_embedding_provider")
    with _connect_schema() as c:
        assert "doc_kind" not in _columns(c, "knowledge_documents")
        assert "evidence_mode" not in _columns(c, "ai_analysis_tasks")
        assert "kind" not in _columns(c, "knowledge_citations")
        assert "kind" not in _columns(c, "risk_citations")
        assert "citations" not in _columns(c, "intervention_results")
        # Prompt：v2 行消失、v1 复活 active（仍 is_demo=true）
        from app.ai import prompts as code_prompts

        for key in code_prompts.FULL_SYSTEM_PROMPTS:
            rows = {
                version: (status, is_demo)
                for version, status, is_demo in c.execute(
                    sa.text("SELECT version, status, is_demo FROM prompt_templates"
                            " WHERE key = :k ORDER BY version"),
                    {"k": key},
                )
            }
            assert rows == {1: ("active", True)}, key
        tables = {
            r[0] for r in c.execute(
                sa.text("SELECT table_name FROM information_schema.tables WHERE table_schema = :s"),
                {"s": SCHEMA},
            )
        }
        assert "state_citations" not in tables
        # 文档数据保留（只删列 / 表）
        count = c.execute(sa.text("SELECT count(*) FROM knowledge_documents")).scalar_one()
        assert count >= 12
