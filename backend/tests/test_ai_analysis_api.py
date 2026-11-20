"""G6：AI 分析任务 API（inline 模式，走真实迁移库与 G5 演示知识库）。

覆盖任务卡验收用例：正常路径 / 门禁与异常 / 追溯与版本 / 诚实性边界 / 权限。
"""
import sqlalchemy as sa

from app.ai.local_demo import LocalDemoLLM
from app.db.base import SessionLocal
from app.models.ai_analysis_task import AiAnalysisTask
from app.models.ai_explanation import AiExplanation
from app.models.ai_analysis_version import AiAnalysisVersion
from app.models.audit_log import AuditLog
from tests.conftest import auth_header
from tests.test_state_api import _calculate, _make_calculable, _setup_case


# ---------------------------------------------------------------- 辅助


def _prepared_case(client, token, name="AI分析客户") -> tuple[int, int]:
    """客户+案例+calculable 任务+State 计算（AI 分析的前置）。"""
    _, case_id = _setup_case(client, token, name=name)
    _make_calculable(client, token, case_id)
    _calculate(client, token, case_id)
    return _, case_id


def _start(client, token, case_id) -> dict:
    resp = client.post(
        f"/api/v1/cases/{case_id}/ai-analysis/start", headers=auth_header(token)
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def _get(client, token, case_id) -> dict:
    resp = client.get(
        f"/api/v1/cases/{case_id}/ai-analysis", headers=auth_header(token)
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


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


def _insert_pending_task(case_id: int, user_id: int) -> int:
    """直接落一条进行中任务（inline 模式下 API 永远同步完成，测并发门禁用）。"""
    with SessionLocal() as db:
        task = AiAnalysisTask(
            case_id=case_id,
            status="pending",
            model_version="local-demo-1",
            triggered_by=user_id,
            is_demo=True,
        )
        db.add(task)
        db.commit()
        db.refresh(task)
        return task.id


def _system_explanations(body: dict, system: str) -> list[dict]:
    current = body["current_version"]
    return [e for e in current["explanations"] if e["system"] == system]


# ---------------------------------------------------------------- 门禁与空态


def test_start_rejected_without_state_result(client, alice_token):
    _, case_id = _setup_case(client, alice_token, name="无状态客户")
    _make_calculable(client, alice_token, case_id)  # 有数据但未计算 State
    resp = client.post(
        f"/api/v1/cases/{case_id}/ai-analysis/start", headers=auth_header(alice_token)
    )
    assert resp.status_code == 409, resp.text
    assert "状态" in resp.json()["message"]


def test_get_before_analysis_returns_explicit_empty(client, alice_token):
    _, case_id = _prepared_case(client, alice_token, name="未分析客户")
    body = _get(client, alice_token, case_id)
    assert body["analyzed"] is False
    assert body["latest_task"] is None
    assert body["current_version"] is None
    assert body["tasks"] == []


def test_start_rejected_when_task_in_flight(client, alice_token, alice_id):
    _, case_id = _prepared_case(client, alice_token, name="进行中客户")
    _insert_pending_task(case_id, alice_id)
    resp = client.post(
        f"/api/v1/cases/{case_id}/ai-analysis/start", headers=auth_header(alice_token)
    )
    assert resp.status_code == 409, resp.text
    assert "进行中" in resp.json()["message"] or "正在" in resp.json()["message"]


# ---------------------------------------------------------------- 正常路径（验收 1）


def test_start_full_flow_inline(client, alice_token):
    _, case_id = _prepared_case(client, alice_token, name="正常路径客户")
    body = _start(client, alice_token, case_id)

    task = body["latest_task"]
    assert task["status"] == "succeeded"
    assert task["model_version"] == "local-demo-1"
    assert task["triggered_by"] is not None
    assert task["started_at"] is not None and task["finished_at"] is not None
    assert task["is_demo"] is True
    assert task["rule_set_version"]  # G4 规则版本快照
    assert task["knowledge_version"]  # G5 知识版本快照
    assert task["error"] is None

    version = body["current_version"]
    assert version["layer"] == "generated"
    assert version["parent_version_id"] is None
    assert version["doctor_status"] == "pending"
    assert "医生审核" in version["customer_draft"]

    # 演示数据：血管+代谢已评估 → 三维 supported；神经固定 insufficient
    vascular = _system_explanations(body, "vascular")
    metabolic = _system_explanations(body, "metabolic")
    nerve = _system_explanations(body, "nerve")
    assert len(vascular) == 3 and len(metabolic) == 3 and len(nerve) == 3
    dims = {"clinical", "functional", "longevity"}
    assert {e["dimension"] for e in vascular} == dims

    for exp in vascular + metabolic:
        assert exp["evidence_status"] == "supported"
        assert len(exp["citations"]) >= 1
        cite = exp["citations"][0]
        # 结论级引用快照全字段（chunk 后续替换不受影响）
        for field in (
            "source_id", "document_id", "chunk_id", "title", "source_type",
            "version", "page", "section", "quote", "evidence_level", "is_demo",
        ):
            assert cite[field] is not None, field
        assert cite["quote"]  # chunk 原文
        assert cite["is_demo"] is True
    for exp in nerve:
        assert exp["evidence_status"] == "insufficient"
        assert exp["citations"] == []
        assert "证据不足" in exp["content"]

    assert _audit_exists("ai_analysis_started", case_id)
    assert _audit_exists("ai_analysis_succeeded", task["id"])


def test_get_returns_latest_task_and_current_version(client, alice_token):
    _, case_id = _prepared_case(client, alice_token, name="查询客户")
    started = _start(client, alice_token, case_id)
    got = _get(client, alice_token, case_id)
    assert got["analyzed"] is True
    assert got["latest_task"]["id"] == started["latest_task"]["id"]
    assert got["current_version"]["id"] == started["current_version"]["id"]
    assert len(got["current_version"]["explanations"]) == 9
    assert len(got["tasks"]) == 1


# ---------------------------------------------------------------- 重新分析 / 历史保留（验收 3）


def test_reanalysis_keeps_history(client, alice_token):
    _, case_id = _prepared_case(client, alice_token, name="重析客户")
    first = _start(client, alice_token, case_id)
    second = _start(client, alice_token, case_id)  # 已完成案例可再次 start

    assert second["latest_task"]["id"] != first["latest_task"]["id"]
    assert len(second["tasks"]) == 2  # 历史任务全保留
    # 当前生效版本指向最新任务的 generated 层
    assert second["current_version"]["task_id"] == second["latest_task"]["id"]
    assert second["current_version"]["layer"] == "generated"


# ---------------------------------------------------------------- 失败 / 重试 / 取消


def test_failed_task_retry_succeeds(client, alice_token, monkeypatch):
    _, case_id = _prepared_case(client, alice_token, name="重试客户")

    def _boom(self, context, system_prompt=None, user_template=None):
        raise RuntimeError("演示 Provider 故障")

    monkeypatch.setattr(LocalDemoLLM, "generate", _boom)
    body = _start(client, alice_token, case_id)
    task = body["latest_task"]
    assert task["status"] == "failed"
    assert "演示 Provider 故障" in task["error"]
    assert body["current_version"] is None  # 失败不落版本
    assert _audit_exists("ai_analysis_failed", task["id"])
    monkeypatch.undo()

    resp = client.post(
        f"/api/v1/ai-analysis/tasks/{task['id']}/retry", headers=auth_header(alice_token)
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "succeeded"

    got = _get(client, alice_token, case_id)
    assert got["latest_task"]["status"] == "succeeded"
    assert got["current_version"] is not None
    assert _audit_exists("ai_analysis_retried", task["id"])


def test_retry_rejected_for_succeeded_task(client, alice_token):
    _, case_id = _prepared_case(client, alice_token, name="重试拒绝客户")
    body = _start(client, alice_token, case_id)
    resp = client.post(
        f"/api/v1/ai-analysis/tasks/{body['latest_task']['id']}/retry",
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 409, resp.text


def test_cancel_pending_task(client, alice_token, alice_id):
    _, case_id = _prepared_case(client, alice_token, name="取消客户")
    task_id = _insert_pending_task(case_id, alice_id)
    resp = client.post(
        f"/api/v1/ai-analysis/tasks/{task_id}/cancel", headers=auth_header(alice_token)
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "cancelled"
    assert _audit_exists("ai_analysis_cancelled", task_id)


def test_cancel_rejected_for_succeeded_task(client, alice_token):
    _, case_id = _prepared_case(client, alice_token, name="取消拒绝客户")
    body = _start(client, alice_token, case_id)
    resp = client.post(
        f"/api/v1/ai-analysis/tasks/{body['latest_task']['id']}/cancel",
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 409, resp.text


# ---------------------------------------------------------------- 医生审核（验收 3）


def test_doctor_adopt_and_query(client, alice_token, alice_id):
    _, case_id = _prepared_case(client, alice_token, name="采纳客户")
    body = _start(client, alice_token, case_id)

    resp = client.post(
        f"/api/v1/ai-analysis/tasks/{body['latest_task']['id']}/doctor-review",
        json={"action": "adopt", "reason": "已复核，与临床判断一致（演示）"},
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["current_version"]["doctor_status"] == "adopted"
    assert _audit_exists("ai_doctor_reviewed", case_id)

    # 存疑标记
    resp = client.post(
        f"/api/v1/ai-analysis/tasks/{body['latest_task']['id']}/doctor-review",
        json={"action": "query", "reason": "第二条解释依据存疑（演示）"},
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["current_version"]["doctor_status"] == "queried"


def test_doctor_edit_creates_new_layer_original_untouched(client, alice_token, alice_id):
    _, case_id = _prepared_case(client, alice_token, name="编辑客户")
    body = _start(client, alice_token, case_id)
    generated = body["current_version"]
    original_rows = {
        e["id"]: e["content"]
        for e in generated["explanations"]
    }
    original_citations = {
        e["id"]: [c["chunk_id"] for c in e["citations"]]
        for e in generated["explanations"]
    }
    target = _system_explanations(body, "vascular")[0]

    resp = client.post(
        f"/api/v1/ai-analysis/tasks/{body['latest_task']['id']}/doctor-review",
        json={
            "action": "edit",
            "reason": "补充既往史语境，替换模板句（演示）",
            "edits": [{"explanation_id": target["id"], "content": "医生改写后的解释内容。"}],
            "customer_draft": "医生改写后的话术草稿，须经发布门禁。",
        },
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 200, resp.text
    edited = resp.json()["current_version"]
    assert edited["id"] != generated["id"]
    assert edited["layer"] == "doctor_edited"
    assert edited["parent_version_id"] == generated["id"]
    assert edited["edited_by"] == alice_id
    assert edited["edited_at"] is not None
    assert edited["edit_reason"] == "补充既往史语境，替换模板句（演示）"
    assert edited["doctor_status"] == "pending"  # 新层待医生采纳
    assert edited["customer_draft"] == "医生改写后的话术草稿，须经发布门禁。"

    # 新层解释为复制+应用编辑：条数一致、目标条已改写
    assert len(edited["explanations"]) == len(generated["explanations"])
    edited_target = next(
        e for e in edited["explanations"] if e["system"] == target["system"]
        and e["dimension"] == target["dimension"]
    )
    assert edited_target["content"] == "医生改写后的解释内容。"
    # 引用快照原样复制到新层
    assert [c["chunk_id"] for c in edited_target["citations"]] == original_citations[target["id"]]

    # 原始 generated 层逐字不变（不可覆盖）
    with SessionLocal() as db:
        for row in db.scalars(
            sa.select(AiExplanation).where(AiExplanation.version_id == generated["id"])
        ).all():
            assert row.content == original_rows[row.id]
        gen_version = db.get(AiAnalysisVersion, generated["id"])
        assert gen_version.customer_draft == generated["customer_draft"]
        assert gen_version.doctor_status in ("pending",)  # 编辑动作不改写原层审核态


def test_doctor_review_validation_errors(client, alice_token):
    _, case_id = _prepared_case(client, alice_token, name="审核校验客户")
    body = _start(client, alice_token, case_id)
    task_id = body["latest_task"]["id"]
    url = f"/api/v1/ai-analysis/tasks/{task_id}/doctor-review"

    # 缺 reason → 422
    resp = client.post(
        url, json={"action": "adopt"}, headers=auth_header(alice_token)
    )
    assert resp.status_code == 422
    # 非法 action → 422
    resp = client.post(
        url,
        json={"action": "publish", "reason": "x"},
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 422
    # edit 指向不存在的解释 → 422
    resp = client.post(
        url,
        json={"action": "edit", "reason": "x", "edits": [{"explanation_id": 999999, "content": "y"}]},
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 422
    # 未分析的任务 id → 404
    resp = client.post(
        "/api/v1/ai-analysis/tasks/999999/doctor-review",
        json={"action": "adopt", "reason": "x"},
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 404


# ---------------------------------------------------------------- 权限（验收 2）


def test_ai_endpoints_access_control(client, alice_token, bob_token):
    _, case_id = _prepared_case(client, alice_token, name="越权AI客户")

    assert (
        client.post(
            f"/api/v1/cases/{case_id}/ai-analysis/start"
        ).status_code
        == 401
    )
    assert client.get(f"/api/v1/cases/{case_id}/ai-analysis").status_code == 401
    assert (
        client.post(
            f"/api/v1/cases/{case_id}/ai-analysis/start",
            headers=auth_header(bob_token),
        ).status_code
        == 404
    )
    assert (
        client.get(
            f"/api/v1/cases/{case_id}/ai-analysis", headers=auth_header(bob_token)
        ).status_code
        == 404
    )
    assert (
        client.get(
            "/api/v1/cases/999999/ai-analysis", headers=auth_header(alice_token)
        ).status_code
        == 404
    )

    # 任务级端点同样按案例属主判 404
    body = _start(client, alice_token, case_id)
    task_id = body["latest_task"]["id"]
    for path in ("retry", "cancel"):
        resp = client.post(
            f"/api/v1/ai-analysis/tasks/{task_id}/{path}",
            headers=auth_header(bob_token),
        )
        assert resp.status_code == 404, path
    resp = client.post(
        f"/api/v1/ai-analysis/tasks/{task_id}/doctor-review",
        json={"action": "adopt", "reason": "x"},
        headers=auth_header(bob_token),
    )
    assert resp.status_code == 404
    assert (
        client.post(f"/api/v1/ai-analysis/tasks/{task_id}/cancel").status_code == 401
    )


# ---------------------------------------------------------------- is_demo 诚实口径（DeepSeek 接入）


def test_real_provider_with_demo_knowledge_stays_demo(client, alice_token, monkeypatch):
    """真实 Provider（is_demo=False）+ 演示知识引用 → 任务/版本仍演示态。

    任务 is_demo = Provider 演示 OR 引用知识演示；知识库 D05 转正前，
    接入真实 LLM 不改变演示标注（引用快照仍来自演示合成 chunk）。
    """
    from app.ai.local_demo import LocalDemoLLM

    class _RealStub:
        name = "deepseek"
        model_version = "deepseek-chat"
        is_demo = False

        def generate(self, context, system_prompt=None, user_template=None):
            # Admin-console：忽略注入模板（真实 Provider 由 DB 模板注入，此处仅验证 OR 规则）
            return LocalDemoLLM().generate(context)  # 引用快照 is_demo=True

    monkeypatch.setattr(
        "app.ai.service.get_llm_provider", lambda *a, **k: _RealStub()
    )
    _, case_id = _prepared_case(client, alice_token, name="真实Provider客户")
    body = _start(client, alice_token, case_id)

    task = body["latest_task"]
    assert task["status"] == "succeeded"
    assert task["model_version"] == "deepseek-chat"
    assert task["is_demo"] is True  # 演示知识把整体拉回演示态
    assert body["current_version"]["is_demo"] is True
    vascular = _system_explanations(body, "vascular")
    assert vascular and vascular[0]["citations"][0]["is_demo"] is True
