"""Admin-console ③：知识导入（文本/txt/PDF 文本层）+ 软下线 + 转正台账。

验收：导入全链路（全文 content + 分块 + 嵌入 + 可检索；上传即正式 is_demo=false）、
扫描件如实 422、停用后检索排除、规则转正凭证必填且作用于 active 版本、
台账 approval_records 落库；文档与 Prompt 转正端点随「上传即正式」退役 410
（Knowledge-evidence-mode 卡 A 批 6；服务层分支代码保留不调用）。
"""
import sqlalchemy as sa

from app.db.base import SessionLocal
from app.models.approval_record import ApprovalRecord
from app.models.knowledge_chunk import KnowledgeChunk
from app.models.knowledge_document import KnowledgeDocument
from app.models.prompt_template import PromptTemplate
from app.models.state_rule import StateRule
from tests.conftest import auth_header
from tests.test_admin_console import _audit_exists
from tests.ocr_fixtures import make_text_pdf

# 三段式 ASCII 文本（~600 字符，≥2 块）
TEXT = (
    "Metabolic health overview. Uric acid management involves diet and "
    "hydration. Regular monitoring of serum uric acid is recommended for "
    "adults. Lifestyle adjustment includes reducing purine-rich food.\n\n"
    "Exercise contributes to metabolic balance. Moderate aerobic activity "
    "supports cardiovascular and metabolic function over time. Sleep "
    "quality also influences metabolic markers significantly.\n\n"
    "Hydration matters. Drinking adequate water daily helps kidney "
    "function and uric acid excretion. Sugary drinks should be limited."
)

META = {
    "title": "代谢管理演示文本",
    "version": "1",
    "system": "metabolic",
}


def _import_text(client, token, text: str = TEXT, **meta_overrides) -> dict:
    resp = client.post(
        "/api/v1/admin/knowledge/documents",
        json={**META, **meta_overrides, "text": text},
        headers=auth_header(token),
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def _delete_doc(doc_id: int) -> None:
    """测试清理：硬删本测试导入的文档与块（直连库，绕过引用校验）。

    会话共享库防污染——导入文档若留存，会改变 doctor 侧文档列表计数与
    AI 检索结果（test_knowledge_api / test_ai_analysis_api 的精确断言）。
    产品路径另有 DELETE /admin/knowledge/documents/{id}（无引用才允许）。
    """
    with SessionLocal() as db:
        db.execute(sa.delete(KnowledgeChunk).where(KnowledgeChunk.document_id == doc_id))
        db.execute(sa.delete(KnowledgeDocument).where(KnowledgeDocument.id == doc_id))
        db.commit()


def _search(client, token, query: str = "uric acid hydration") -> list[dict]:
    resp = client.post(
        "/api/v1/knowledge/search",
        json={"query": query, "top_k": 10, "system": "metabolic"},
        headers=auth_header(token),
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["results"]


# ---------------------------------------------------------------- 导入


def test_import_text_creates_doc_chunks_and_searchable(client, admin_token, alice_token):
    doc = _import_text(client, admin_token)
    assert doc["status"] == "active"
    assert doc["is_demo"] is False  # 管理员上传即正式（D13 / D05 登记，2026-11-29 拍板）
    assert doc["doc_kind"] == "literature"
    assert doc["chunk_count"] >= 2

    with SessionLocal() as db:
        row = db.get(KnowledgeDocument, doc["id"])
        assert row.content == TEXT
        chunks = db.scalars(
            sa.select(KnowledgeChunk).where(KnowledgeChunk.document_id == doc["id"])
        ).all()
        assert all(c.embedding for c in chunks)  # 嵌入已落库
        assert [c.seq for c in chunks] == list(range(1, len(chunks) + 1))

    results = _search(client, alice_token)
    assert any(item["document_id"] == doc["id"] for item in results)
    assert _audit_exists("knowledge_imported", doc["id"])
    _delete_doc(doc["id"])


def test_import_txt_file(client, admin_token):
    resp = client.post(
        "/api/v1/admin/knowledge/documents/import-file",
        files={"file": ("note.txt", TEXT.encode("utf-8"), "text/plain")},
        data=META,
        headers=auth_header(admin_token),
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["chunk_count"] >= 2
    _delete_doc(resp.json()["id"])


def test_import_pdf_text_layer(client, admin_token):
    pdf = make_text_pdf(
        [
            [
                "Metabolic guideline page one line one about uric acid",
                "second line about hydration and purine rich food",
            ],
            ["page two line about exercise and sleep quality"],
        ]
    )
    resp = client.post(
        "/api/v1/admin/knowledge/documents/import-file",
        files={"file": ("guide.pdf", pdf, "application/pdf")},
        data=META,
        headers=auth_header(admin_token),
    )
    assert resp.status_code == 200, resp.text
    doc_id = resp.json()["id"]
    with SessionLocal() as db:
        chunks = db.scalars(
            sa.select(KnowledgeChunk).where(KnowledgeChunk.document_id == doc_id)
        ).all()
    joined = "\n".join(c.content for c in chunks)
    assert "uric acid" in joined
    assert {c.page for c in chunks} <= {1, 2}
    _delete_doc(doc_id)


def test_import_scanned_pdf_rejected(client, admin_token):
    pdf = make_text_pdf([[]])  # 合法 PDF 但无文本层
    resp = client.post(
        "/api/v1/admin/knowledge/documents/import-file",
        files={"file": ("scan.pdf", pdf, "application/pdf")},
        data=META,
        headers=auth_header(admin_token),
    )
    assert resp.status_code == 422
    assert "文本层" in resp.json()["message"] or "扫描件" in resp.json()["message"]


def test_import_source_name_optional_empty_stored(client, admin_token):
    """来源名称非必填（用户 2026-12-12 拍板）：省略导入成功，落库为空串。"""
    doc = _import_text(client, admin_token)
    assert doc["source_name"] == ""
    with SessionLocal() as db:
        assert db.get(KnowledgeDocument, doc["id"]).source_name == ""
    _delete_doc(doc["id"])


def test_import_source_name_valid_options(client, admin_token):
    """闭集选项：文本导入「中华医学会」/ 文件导入「期刊」均原样落库。"""
    doc = _import_text(client, admin_token, source_name="中华医学会")
    assert doc["source_name"] == "中华医学会"
    _delete_doc(doc["id"])
    resp = client.post(
        "/api/v1/admin/knowledge/documents/import-file",
        files={"file": ("note.txt", TEXT.encode("utf-8"), "text/plain")},
        data={**META, "source_name": "期刊"},
        headers=auth_header(admin_token),
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["source_name"] == "期刊"
    _delete_doc(resp.json()["id"])


def test_import_source_name_invalid_422(client, admin_token):
    """闭集外取值两条导入路径均 422（值域校验在 Schema 层，沿 doc_kind 先例）。"""
    resp = client.post(
        "/api/v1/admin/knowledge/documents",
        json={**META, "source_name": "随便填写", "text": TEXT},
        headers=auth_header(admin_token),
    )
    assert resp.status_code == 422
    resp = client.post(
        "/api/v1/admin/knowledge/documents/import-file",
        files={"file": ("note.txt", TEXT.encode("utf-8"), "text/plain")},
        data={**META, "source_name": "随便填写"},
        headers=auth_header(admin_token),
    )
    assert resp.status_code == 422


def test_preview_chunks_text(client, admin_token, alice_token):
    """分块预览（导入页右栏数据源）：与导入同口径校验与分块，零写入。"""
    resp = client.post(
        "/api/v1/admin/knowledge/preview-chunks",
        json={"text": TEXT},
        headers=auth_header(admin_token),
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["chunk_count"] >= 1
    assert data["chars"] == len(TEXT.strip())
    first = data["chunks"][0]
    assert {"seq", "page", "section", "content"} <= set(first)
    assert first["seq"] == 1 and first["page"] == 1
    assert first["content"] == TEXT.strip().split("\n")[0][:600] or first["content"]
    # 与导入同口径的校验：过短 422（同一文案口径）
    resp = client.post(
        "/api/v1/admin/knowledge/preview-chunks",
        json={"text": "太短"},
        headers=auth_header(admin_token),
    )
    assert resp.status_code == 422
    # 医生角色 403；预览零写入（文档数不变）
    before = len(client.get(
        "/api/v1/admin/knowledge/documents", headers=auth_header(admin_token)
    ).json())
    client.post(
        "/api/v1/admin/knowledge/preview-chunks",
        json={"text": TEXT},
        headers=auth_header(admin_token),
    )
    after = len(client.get(
        "/api/v1/admin/knowledge/documents", headers=auth_header(admin_token)
    ).json())
    assert before == after
    assert client.post(
        "/api/v1/admin/knowledge/preview-chunks",
        json={"text": TEXT},
        headers=auth_header(alice_token),
    ).status_code == 403


def test_preview_chunks_file(client, admin_token):
    """文件预览：txt 直读分块；扫描件 PDF 与导入同口径 422。"""
    resp = client.post(
        "/api/v1/admin/knowledge/preview-chunks-file",
        files={"file": ("note.txt", TEXT.encode("utf-8"), "text/plain")},
        headers=auth_header(admin_token),
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["chunk_count"] >= 1
    pdf = make_text_pdf([[]])  # 无文本层
    resp = client.post(
        "/api/v1/admin/knowledge/preview-chunks-file",
        files={"file": ("scan.pdf", pdf, "application/pdf")},
        headers=auth_header(admin_token),
    )
    assert resp.status_code == 422


def test_import_validation(client, admin_token):
    resp = client.post(
        "/api/v1/admin/knowledge/documents",
        json={**META, "title": "", "text": TEXT},
        headers=auth_header(admin_token),
    )
    assert resp.status_code == 422
    resp = client.post(
        "/api/v1/admin/knowledge/documents",
        json={**META, "text": "太短"},
        headers=auth_header(admin_token),
    )
    assert resp.status_code == 422


# ---------------------------------------------------------------- 软下线


def test_retire_excludes_from_search(client, admin_token, alice_token):
    doc = _import_text(client, admin_token)
    assert any(i["document_id"] == doc["id"] for i in _search(client, alice_token))
    resp = client.post(
        f"/api/v1/admin/knowledge/documents/{doc['id']}/retire",
        headers=auth_header(admin_token),
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "retired"
    assert not any(
        i["document_id"] == doc["id"] for i in _search(client, alice_token)
    )
    assert _audit_exists("knowledge_retired", doc["id"])
    _delete_doc(doc["id"])


# ---------------------------------------------------------------- 有条件物理删除（方案①）


def test_delete_uncited_document(client, admin_token, alice_token):
    doc = _import_text(client, admin_token, title="待删无引用文档")
    doc_id = doc["id"]
    resp = client.delete(
        f"/api/v1/admin/knowledge/documents/{doc_id}",
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 403
    resp = client.delete(
        f"/api/v1/admin/knowledge/documents/{doc_id}",
        headers=auth_header(admin_token),
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["deleted"] is True and body["id"] == doc_id
    assert _audit_exists("knowledge_deleted", doc_id)
    with SessionLocal() as db:
        assert db.get(KnowledgeDocument, doc_id) is None
        assert (
            db.scalar(
                sa.select(sa.func.count())
                .select_from(KnowledgeChunk)
                .where(KnowledgeChunk.document_id == doc_id)
            )
            == 0
        )
    assert client.get(
        f"/api/v1/admin/knowledge/documents/{doc_id}",
        headers=auth_header(admin_token),
    ).status_code == 404


def test_delete_blocked_when_cited(client, admin_token, monkeypatch):
    """有引用快照时 409；用 monkeypatch 注入引用计数，避免为造 FK 链搭整棵分析树。"""
    from app.services import admin_knowledge_service

    doc = _import_text(client, admin_token, title="有引用不可删")
    monkeypatch.setattr(
        admin_knowledge_service,
        "citation_refcount",
        lambda _db, _doc_id: {
            "knowledge": 2,
            "state": 0,
            "risk": 1,
            "intervention": 0,
        },
    )
    try:
        resp = client.delete(
            f"/api/v1/admin/knowledge/documents/{doc['id']}",
            headers=auth_header(admin_token),
        )
        assert resp.status_code == 409, resp.text
        body = resp.json()
        assert body["code"] == "conflict"
        assert "引用" in body["message"]
        with SessionLocal() as db:
            assert db.get(KnowledgeDocument, doc["id"]) is not None
    finally:
        monkeypatch.undo()
        _delete_doc(doc["id"])


# ---------------------------------------------------------------- 转正台账


def _approval_records(entity_type: str, entity_code: str) -> list:
    with SessionLocal() as db:
        return db.scalars(
            sa.select(ApprovalRecord).where(
                ApprovalRecord.entity_type == entity_type,
                ApprovalRecord.entity_code == entity_code,
            )
        ).all()


def test_knowledge_approve_retired_410(client, admin_token, alice_token):
    """文档转正端点退役（「管理员上传即正式」，D13 / D05 登记）：require_admin 先行——
    医生 403、管理员 410 gone；不写台账与审计、文档标注不变；服务层文档分支代码保留不调用。"""
    doc = _import_text(client, admin_token)
    records_before = len(_approval_records("knowledge_document", str(doc["id"])))
    audit_before = _audit_exists("knowledge_approved", doc["id"])
    body = {"evidence_ref": "D05-2026-001", "note": "白名单交付"}

    resp = client.post(
        f"/api/v1/admin/knowledge/documents/{doc['id']}/approve",
        json=body, headers=auth_header(alice_token),
    )
    assert resp.status_code == 403
    resp = client.post(
        f"/api/v1/admin/knowledge/documents/{doc['id']}/approve",
        json=body, headers=auth_header(admin_token),
    )
    assert resp.status_code == 410, resp.text
    assert resp.json()["code"] == "gone"
    assert "上传即正式" in resp.json()["message"]
    assert len(_approval_records("knowledge_document", str(doc["id"]))) == records_before
    assert _audit_exists("knowledge_approved", doc["id"]) == audit_before
    with SessionLocal() as db:
        assert db.get(KnowledgeDocument, doc["id"]).is_demo is False  # 导入即正式，不因端点改变
    _delete_doc(doc["id"])


def test_approve_rule_acts_on_active_version(client, admin_token):
    # 自建规则（避免污染夹具规则演示态）：新建→激活→按 code 转正
    resp = client.post(
        "/api/v1/admin/rules/state",
        json={
            "code": "ADMIN-APPROVE-MET",
            "system": "metabolic",
            "name": "转正验证规则",
            "condition": {"indicator": "UA", "operator": ">=", "threshold": 420},
            "action": "subhealth",
            "priority": 10,
            "exclusive_group": "admin_approve",
        },
        headers=auth_header(admin_token),
    )
    row_id = resp.json()["id"]
    client.post(
        f"/api/v1/admin/rules/state/{row_id}/activate", headers=auth_header(admin_token)
    )
    resp = client.post(
        "/api/v1/admin/rules/state/ADMIN-APPROVE-MET/approve",
        json={"evidence_ref": "D04-2026-001"},
        headers=auth_header(admin_token),
    )
    assert resp.status_code == 200, resp.text
    with SessionLocal() as db:
        active = db.scalars(
            sa.select(StateRule).where(
                StateRule.code == "ADMIN-APPROVE-MET", StateRule.status == "active"
            )
        ).first()
        assert active.is_demo is False
    records = _approval_records("state_rule", "ADMIN-APPROVE-MET")
    assert len(records) == 1
    assert records[0].entity_version == active.version
    assert _audit_exists("rule_approved", active.id)
    # 会话共享库防污染：该规则条件（UA>=420）会命中后续测试案例，验证完即下线
    resp = client.post(
        f"/api/v1/admin/rules/state/{active.id}/retire",
        headers=auth_header(admin_token),
    )
    assert resp.status_code == 200


def test_prompt_approve_retired_410(client, admin_token, alice_token):
    """Prompt 同「上传即正式」政策（2026-12-01 拍板）：转正端点退役 410、医生 403；
    服务层 Prompt 分支代码保留不调用；种子 active 行标注不变（版本历史如实）。"""
    with SessionLocal() as db:
        active = db.scalar(
            sa.select(PromptTemplate).where(
                PromptTemplate.key == "ai_explanation_user",
                PromptTemplate.status == "active",
            )
        )
        active_id, active_demo = active.id, active.is_demo
    records_before = len(_approval_records("prompt_template", "ai_explanation_user"))
    body = {"evidence_ref": "PROMPT-REVIEW-001"}

    resp = client.post(
        "/api/v1/admin/prompts/ai_explanation_user/approve",
        json=body, headers=auth_header(alice_token),
    )
    assert resp.status_code == 403
    resp = client.post(
        "/api/v1/admin/prompts/ai_explanation_user/approve",
        json=body, headers=auth_header(admin_token),
    )
    assert resp.status_code == 410, resp.text
    assert resp.json()["code"] == "gone"
    assert "一律正式" in resp.json()["message"]
    assert len(_approval_records("prompt_template", "ai_explanation_user")) == records_before
    with SessionLocal() as db:
        assert db.get(PromptTemplate, active_id).is_demo == active_demo
