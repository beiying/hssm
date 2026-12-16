"""admin「管理员上传即正式」政策落地（Knowledge-evidence-mode 卡 A 批 6）。

知识导入 is_demo=false 且写入 doc_kind（JSON / 文件表单；非法 422）；Prompt 新建版本一律
正式（不继承 active 的演示态）；ai-config 暴露依据模式 / top-k / 规则型文档计数。
文档与 Prompt 转正端点 410 退役见 test_admin_knowledge（台账助手在同文件）。
"""
import sqlalchemy as sa

from app.core.config import get_settings
from app.db.base import SessionLocal
from app.models.knowledge_document import KnowledgeDocument
from app.models.prompt_template import FULL_STATE_USER_KEY, PromptTemplate
from tests.conftest import auth_header
from tests.test_admin_knowledge import META, TEXT, _delete_doc, _import_text

RULE_KINDS = {"rule_state", "rule_risk", "rule_intervention"}


def _ai_config(client, admin_token) -> dict:
    resp = client.get("/api/v1/admin/ai-config", headers=auth_header(admin_token))
    assert resp.status_code == 200, resp.text
    return resp.json()


def _doc_count() -> int:
    with SessionLocal() as db:
        return db.scalar(sa.select(sa.func.count()).select_from(KnowledgeDocument))


# ---------------------------------------------------------------- 导入即正式 + doc_kind


def test_import_text_is_formal_and_writes_doc_kind(client, admin_token):
    doc = _import_text(client, admin_token, doc_kind="rule_state")
    assert doc["is_demo"] is False
    assert doc["doc_kind"] == "rule_state"
    with SessionLocal() as db:
        row = db.get(KnowledgeDocument, doc["id"])
        assert row.is_demo is False and row.doc_kind == "rule_state"
        assert row.status == "active"
    _delete_doc(doc["id"])


def test_import_text_defaults_to_literature(client, admin_token):
    doc = _import_text(client, admin_token)
    assert doc["is_demo"] is False and doc["doc_kind"] == "literature"
    _delete_doc(doc["id"])


def test_import_file_form_writes_doc_kind(client, admin_token):
    resp = client.post(
        "/api/v1/admin/knowledge/documents/import-file",
        files={"file": ("rules.txt", TEXT.encode("utf-8"), "text/plain")},
        data={**META, "doc_kind": "rule_risk"},
        headers=auth_header(admin_token),
    )
    assert resp.status_code == 200, resp.text
    doc = resp.json()
    assert doc["is_demo"] is False and doc["doc_kind"] == "rule_risk"
    _delete_doc(doc["id"])


def test_import_illegal_doc_kind_rejected_422(client, admin_token):
    before = _doc_count()
    resp = client.post(
        "/api/v1/admin/knowledge/documents",
        json={**META, "doc_kind": "guideline", "text": TEXT},
        headers=auth_header(admin_token),
    )
    assert resp.status_code == 422, resp.text
    resp = client.post(
        "/api/v1/admin/knowledge/documents/import-file",
        files={"file": ("note.txt", TEXT.encode("utf-8"), "text/plain")},
        data={**META, "doc_kind": "guideline"},
        headers=auth_header(admin_token),
    )
    assert resp.status_code == 422, resp.text
    assert _doc_count() == before  # 拒绝即不落库


# ---------------------------------------------------------------- Prompt 新建即正式


def test_create_prompt_version_is_formal_not_inherited(client, admin_token):
    """full_analysis_state_user 的 active 为 v1 种子（演示态）：新建版本不继承，一律正式。"""
    with SessionLocal() as db:
        active = db.scalar(
            sa.select(PromptTemplate).where(
                PromptTemplate.key == FULL_STATE_USER_KEY,
                PromptTemplate.status == "active",
            )
        )
        assert active is not None and active.is_demo is True  # 前提：active 仍是演示态
    resp = client.post(
        f"/api/v1/admin/prompts/{FULL_STATE_USER_KEY}/versions",
        # user 模板内容须含 {{context_json}} 占位符（既有校验）
        json={"content": "新建版本正式态（测试）{{context_json}}"},
        headers=auth_header(admin_token),
    )
    assert resp.status_code == 200, resp.text
    created = resp.json()
    assert created["status"] == "draft" and created["is_demo"] is False
    with SessionLocal() as db:  # 共享库清理：删本用例创建的版本行
        db.execute(sa.delete(PromptTemplate).where(PromptTemplate.id == created["id"]))
        db.commit()


# ---------------------------------------------------------------- ai-config 依据模式


def test_ai_config_exposes_evidence_fields_and_rule_doc_counts(client, admin_token):
    body = _ai_config(client, admin_token)
    assert body["evidence_mode"] == "rule_corpus"  # conftest 钉死的测试基线
    assert body["knowledge_top_k"] == 3
    assert set(body["rule_doc_counts"]) == RULE_KINDS
    assert all(isinstance(v, int) for v in body["rule_doc_counts"].values())

    doc = _import_text(client, admin_token, doc_kind="rule_intervention")
    try:
        after = _ai_config(client, admin_token)
        assert (
            after["rule_doc_counts"]["rule_intervention"]
            == body["rule_doc_counts"]["rule_intervention"] + 1
        )
        for kind in RULE_KINDS - {"rule_intervention"}:
            assert after["rule_doc_counts"][kind] == body["rule_doc_counts"][kind]
    finally:
        _delete_doc(doc["id"])


def test_ai_config_evidence_mode_follows_setting(client, admin_token, monkeypatch):
    monkeypatch.setenv("AI_EVIDENCE_MODE", "knowledge_only")
    get_settings.cache_clear()
    try:
        assert _ai_config(client, admin_token)["evidence_mode"] == "knowledge_only"
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()
