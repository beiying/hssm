"""G10：审核后报告发布 API（生成/发布/版本不可覆盖/H5·PDF 公开 token，真实迁移库）。

覆盖任务卡验收用例：正常路径 / 发布门禁 / 版本与不可覆盖 / 公开链接边界 /
快照固化 / 权限与审计 / 诚实性边界。
"""
import hashlib
import json
import time

import sqlalchemy as sa

from app.core.security import create_report_token
from app.db.base import SessionLocal
from app.models.ai_analysis_version import AiAnalysisVersion
from app.models.audit_log import AuditLog
from app.models.knowledge_chunk import KnowledgeChunk
from app.models.report_version import ReportVersion
from app.storage import get_storage
from tests.conftest import auth_header
from tests.test_ai_analysis_api import _start
from tests.test_intervention_api import _calc as _calc_iv
from tests.test_report_sections import _full_chain
from tests.test_risk_api import _calc_risk, _calc_state
from tests.test_state_api import _make_calculable, _setup_case


def _hdr(token: str) -> dict:
    return auth_header(token)


def _generate(client, token, case_id):
    return client.post(f"/api/v1/cases/{case_id}/report/generate", headers=_hdr(token))


def _get_report(client, token, case_id) -> dict:
    resp = client.get(f"/api/v1/cases/{case_id}/report", headers=_hdr(token))
    assert resp.status_code == 200, resp.text
    return resp.json()


def _publish(client, token, case_id, note="已逐章节复核，同意发布。"):
    return client.post(
        f"/api/v1/cases/{case_id}/report/publish",
        headers=_hdr(token),
        json={"doctor_review_note": note},
    )


def _adopt_ai(client, token, case_id):
    task_id = client.get(
        f"/api/v1/cases/{case_id}/ai-analysis", headers=_hdr(token)
    ).json()["latest_task"]["id"]
    resp = client.post(
        f"/api/v1/ai-analysis/tasks/{task_id}/doctor-review",
        headers=_hdr(token),
        json={"action": "adopt", "reason": "报告发布前逐条核对"},
    )
    assert resp.status_code == 200, resp.text


def _ready_case(client, token, name="报告发布客户") -> int:
    case_id = _full_chain(client, token, name=name)
    _adopt_ai(client, token, case_id)
    return case_id


def _published_case(client, token, name="已发布客户") -> tuple[int, dict]:
    case_id = _ready_case(client, token, name=name)
    assert _generate(client, token, case_id).status_code == 200
    resp = _publish(client, token, case_id)
    assert resp.status_code == 200, resp.text
    return case_id, resp.json()


def _audit_exists(event_type: str, entity_id) -> bool:
    with SessionLocal() as db:
        row = db.execute(
            sa.select(AuditLog)
            .where(
                AuditLog.event_type == event_type,
                AuditLog.entity_id == str(entity_id),
            )
            .limit(1)
        ).scalar()
    return row is not None


def _db_version(case_id: int, version_no: int) -> ReportVersion:
    with SessionLocal() as db:
        row = db.execute(
            sa.select(ReportVersion).where(
                ReportVersion.case_id == case_id,
                ReportVersion.version_no == version_no,
            )
        ).scalar()
        assert row is not None
        return row


# ---------------------------------------------------------------- 生成与门禁


def test_generate_requires_state(client, alice_token):
    _, case_id = _setup_case(client, alice_token, name="无状态报告客户")
    resp = _generate(client, alice_token, case_id)
    assert resp.status_code == 409
    assert "系统总览" in resp.json()["message"]


def test_generate_creates_draft_and_rebuilds(client, alice_token):
    case_id = _ready_case(client, alice_token, name="草稿客户")
    resp = _generate(client, alice_token, case_id)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["generated"] is True
    assert len(body["versions"]) == 1
    assert body["versions"][0]["status"] == "draft"
    assert body["latest"]["version_no"] == 1
    assert body["latest"]["h5"] is None  # 未发布无链接
    assert body["publishable"] is True
    assert all(item["passed"] for item in body["gate"])
    assert body["template"]["is_demo"] is True

    # 重复生成：同版本号覆盖重建（仍是 v1 一条 draft）
    assert _generate(client, alice_token, case_id).status_code == 200
    body = _get_report(client, alice_token, case_id)
    assert len(body["versions"]) == 1
    assert body["versions"][0]["version_no"] == 1
    assert _audit_exists("report_generated", case_id)


def test_generate_after_publish_increments_version(client, alice_token):
    case_id, _ = _published_case(client, alice_token, name="版本递增客户")
    assert _generate(client, alice_token, case_id).status_code == 200
    body = _get_report(client, alice_token, case_id)
    assert [v["version_no"] for v in body["versions"]] == [2, 1]
    assert body["latest"]["version_no"] == 2
    assert body["latest"]["status"] == "draft"


def test_publish_gate_blocks_pending_ai(client, alice_token):
    """AI 已分析未审核：409 + 门禁清单逐项引导（PRD 13.3 对外 AI 内容必须审核）。"""
    case_id = _full_chain(client, alice_token, name="AI未审发布客户")
    assert _generate(client, alice_token, case_id).status_code == 200
    resp = _publish(client, alice_token, case_id)
    assert resp.status_code == 409
    gate = {i["key"]: i for i in resp.json()["details"]}
    assert gate["ai_reviewed"]["passed"] is False
    assert gate["ai_reviewed"]["target"] == "/ai-analysis"

    # 补审核后放行
    _adopt_ai(client, alice_token, case_id)
    assert _publish(client, alice_token, case_id).status_code == 200


def test_publish_gate_blocks_missing_risk_and_interventions(client, alice_token):
    _, case_id = _setup_case(client, alice_token, name="缺风险干预发布客户")
    _make_calculable(client, alice_token, case_id)
    _calc_state(client, alice_token, case_id)
    _start(client, alice_token, case_id)
    _adopt_ai(client, alice_token, case_id)
    assert _generate(client, alice_token, case_id).status_code == 200
    resp = _publish(client, alice_token, case_id)
    assert resp.status_code == 409
    gate = {i["key"]: i for i in resp.json()["details"]}
    assert gate["risk_calculated"]["passed"] is False
    assert gate["interventions_calculated"]["passed"] is False
    assert gate["state_calculated"]["passed"] is True


def test_publish_requires_note_and_generated_draft(client, alice_token):
    case_id = _ready_case(client, alice_token, name="缺意见客户")
    # 未生成直接发布 → 409
    resp = _publish(client, alice_token, case_id)
    assert resp.status_code == 409
    # 生成后空意见 / 超长意见 → 422
    assert _generate(client, alice_token, case_id).status_code == 200
    resp = _publish(client, alice_token, case_id, note="")
    assert resp.status_code == 422
    resp = _publish(client, alice_token, case_id, note="长" * 2001)
    assert resp.status_code == 422


# ---------------------------------------------------------------- 发布与不可覆盖


def test_publish_full_flow_with_pdf_and_ai_layer(client, alice_token):
    case_id, body = _published_case(client, alice_token, name="完整发布客户")
    latest = body["latest"]
    assert latest["status"] == "published"
    assert latest["doctor_review_note"] == "已逐章节复核，同意发布。"
    assert latest["published_at"]
    assert latest["pdf_available"] is True
    assert latest["h5"]["token"]
    assert latest["h5"]["url_path"].startswith("/h5/report/")
    assert latest["content"]["review"]["doctor_review_note"] == "已逐章节复核，同意发布。"
    assert latest["content"]["review"]["published_at"]

    # PDF 落对象存储：真实字节、真 PDF 头、DB 无 Base64
    row = _db_version(case_id, 1)
    assert row.pdf_storage_key
    pdf_bytes = get_storage().read(row.pdf_storage_key)
    assert pdf_bytes[:5] == b"%PDF-"
    blob = json.dumps(row.content, ensure_ascii=False)
    assert "base64" not in blob.lower()

    # AI published 层：parent=当前版本、状态沿用、归属本案例任务
    with SessionLocal() as db:
        task_ids = [
            r[0]
            for r in db.execute(
                sa.text("SELECT id FROM ai_analysis_tasks WHERE case_id = :cid"),
                {"cid": case_id},
            )
        ]
        pub_layer = db.execute(
            sa.select(AiAnalysisVersion)
            .where(
                AiAnalysisVersion.task_id.in_(task_ids),
                AiAnalysisVersion.layer == "published",
            )
        ).scalar()
    assert pub_layer is not None
    assert pub_layer.parent_version_id is not None
    assert pub_layer.doctor_status == "adopted"

    assert _audit_exists("report_published", case_id)
    assert _audit_exists("report_generated", case_id)


def test_published_version_immutable_snapshot(client, alice_token):
    """已发布 v1 内容固化：其后修改知识 chunk / 重算 / 改标注，v1 逐字不变。"""
    case_id, body = _published_case(client, alice_token, name="快照固化客户")
    before = json.dumps(_db_version(case_id, 1).content, ensure_ascii=False, sort_keys=True)

    # 改知识 chunk 原文（引用快照不受影响的 G6/G7 语义在报告侧兜底锁定）
    with SessionLocal() as db:
        chunk = db.execute(sa.select(KnowledgeChunk).limit(1)).scalar()
        chunk.content = "被改写的知识原文" + str(chunk.id)
        db.commit()

    # 生成 v2 并发布（内容重建自当前数据）
    assert _generate(client, alice_token, case_id).status_code == 200
    assert _publish(client, alice_token, case_id, note="第二次发布").status_code == 200

    after = json.dumps(_db_version(case_id, 1).content, ensure_ascii=False, sort_keys=True)
    assert after == before

    body = _get_report(client, alice_token, case_id)
    assert [v["version_no"] for v in body["versions"]] == [2, 1]
    assert body["latest"]["version_no"] == 2  # 默认指向最新已发布
    assert all(v["status"] == "published" for v in body["versions"])


def test_h5_link_regeneration_invalidates_old(client, alice_token):
    case_id, body = _published_case(client, alice_token, name="链接轮换客户")
    old_token = body["latest"]["h5"]["token"]
    # token 载荷仅 iat/exp（秒级）：同秒两次签发字节级相同，跨秒消除假失败
    time.sleep(1.1)
    resp = client.post(f"/api/v1/cases/{case_id}/report/h5-link", headers=_hdr(alice_token))
    assert resp.status_code == 200, resp.text
    new_token = resp.json()["token"]

    assert new_token != old_token
    assert client.get(f"/api/v1/public/report-h5/{old_token}").status_code == 404
    assert client.get(f"/api/v1/public/report-h5/{new_token}").status_code == 200
    assert _audit_exists("report_h5_link_regenerated", case_id)


# ---------------------------------------------------------------- 公开链接边界


def test_public_h5_and_pdf_no_auth(client, alice_token):
    case_id, body = _published_case(client, alice_token, name="公开访问客户")
    token = body["latest"]["h5"]["token"]

    h5 = client.get(f"/api/v1/public/report-h5/{token}")  # 无 Authorization
    assert h5.status_code == 200, h5.text
    payload = h5.json()
    assert payload["version_no"] == 1
    assert payload["is_demo"] is True
    assert payload["disclaimer"]
    assert payload["content"]["review"]["version_no"] == 1

    pdf = client.get(f"/api/v1/public/report-pdf/{token}")
    assert pdf.status_code == 200
    assert pdf.headers["content-type"].startswith("application/pdf")
    assert pdf.content[:5] == b"%PDF-"
    assert _audit_exists("report_pdf_exported", _db_version(case_id, 1).id)


def test_public_token_boundaries(client, alice_token):
    case_id, body = _published_case(client, alice_token, name="token 边界客户")
    token = body["latest"]["h5"]["token"]

    # 篡改 / 垃圾 token → 404
    assert client.get("/api/v1/public/report-h5/not-a-token").status_code == 404
    assert client.get(f"/api/v1/public/report-h5/{token[:-4]}xxxx").status_code == 404

    # token 绑定版本：发布 v2 后，v1 token 仍返回 v1 内容
    assert _generate(client, alice_token, case_id).status_code == 200
    assert _publish(client, alice_token, case_id, note="v2").status_code == 200
    h5 = client.get(f"/api/v1/public/report-h5/{token}")
    assert h5.status_code == 200
    assert h5.json()["version_no"] == 1

    # 过期 token → 404（负 TTL 造 past-exp，哈希对齐后仍拒；放在最后因其改写行哈希）
    row = _db_version(case_id, 1)
    expired_token, _ = create_report_token(row.id, ttl_seconds=-60)
    with SessionLocal() as db:
        db.execute(
            sa.update(ReportVersion)
            .where(ReportVersion.id == row.id)
            .values(h5_token_hash=hashlib.sha256(expired_token.encode()).hexdigest())
        )
        db.commit()
    assert client.get(f"/api/v1/public/report-h5/{expired_token}").status_code == 404


def test_get_report_specific_version(client, alice_token):
    """版本历史切换查看：?version_no= 返回该版本内容；不存在 404。"""
    case_id, _ = _published_case(client, alice_token, name="版本查看客户")
    assert _generate(client, alice_token, case_id).status_code == 200
    assert _publish(client, alice_token, case_id, note="v2 发布").status_code == 200

    resp = client.get(
        f"/api/v1/cases/{case_id}/report?version_no=1", headers=_hdr(alice_token)
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["latest"]["version_no"] == 1
    assert body["latest"]["content"]["review"]["doctor_review_note"] == "已逐章节复核，同意发布。"

    resp = client.get(
        f"/api/v1/cases/{case_id}/report?version_no=99", headers=_hdr(alice_token)
    )
    assert resp.status_code == 404


# ---------------------------------------------------------------- 权限与诚实性


def test_doctor_endpoints_auth_and_ownership(client, alice_token, bob_token):
    case_id, _ = _published_case(client, alice_token, name="权限客户")

    # 未登录 401（4 个医生端点）
    for method, path in [
        ("post", f"/api/v1/cases/{case_id}/report/generate"),
        ("get", f"/api/v1/cases/{case_id}/report"),
        ("post", f"/api/v1/cases/{case_id}/report/publish"),
        ("post", f"/api/v1/cases/{case_id}/report/h5-link"),
    ]:
        resp = getattr(client, method)(path)
        assert resp.status_code == 401, (method, path)

    # 他人案例 404
    assert _generate(client, bob_token, case_id).status_code == 404
    assert client.get(
        f"/api/v1/cases/{case_id}/report", headers=_hdr(bob_token)
    ).status_code == 404
    assert _publish(client, bob_token, case_id).status_code == 404


def test_report_demo_marks_and_empty_state(client, alice_token):
    """模板 is_demo 三重标注 + 从未生成显式空态 + H5 演示标注。"""
    _, case_id = _setup_case(client, alice_token, name="空报告客户")
    body = _get_report(client, alice_token, case_id)
    assert body["generated"] is False
    assert body["versions"] == []
    assert body["latest"] is None
    assert body["publishable"] is False
    assert any(not i["passed"] for i in body["gate"])

    case_id, published = _published_case(client, alice_token, name="演示标注客户")
    assert published["template"]["is_demo"] is True
    token = published["latest"]["h5"]["token"]
    h5 = client.get(f"/api/v1/public/report-h5/{token}").json()
    assert h5["is_demo"] is True
    assert "演示" in h5["disclaimer"]
