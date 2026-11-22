"""AI 分析任务 API（AI-triple-engine：新唯一入口 + 任务生命周期 + 医生审核）。

inline 模式走真实迁移库与演示知识库；一次 full_analysis 同时产出三段结论
与 24 条解释（8 系统 × 3 维）。旧 /start 入口 410 退役。
"""
import sqlalchemy as sa

from app.ai.runner import ScriptedDemoRunner
from app.db.base import SessionLocal
from app.models.ai_analysis_task import AiAnalysisTask
from app.models.ai_analysis_version import AiAnalysisVersion
from app.models.ai_explanation import AiExplanation
from app.models.audit_log import AuditLog
from tests.conftest import auth_header
from tests.test_state_api import _make_calculable, _setup_case


# ---------------------------------------------------------------- 辅助


def _prepared_case(client, token, name="AI分析客户") -> tuple[int, int]:
    """客户+案例+calculable 任务（full_analysis 唯一前置：指标校验完成）。"""
    customer_id, case_id = _setup_case(client, token, name=name)
    _make_calculable(client, token, case_id)
    return customer_id, case_id


def _start(client, token, case_id) -> dict:
    resp = client.post(
        f"/api/v1/cases/{case_id}/ai-analysis", headers=auth_header(token)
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


def test_old_start_endpoint_retired(client, alice_token):
    _, case_id = _prepared_case(client, alice_token, name="旧入口客户")
    resp = client.post(
        f"/api/v1/cases/{case_id}/ai-analysis/start",
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 410
    assert resp.json()["code"] == "gone"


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
        f"/api/v1/cases/{case_id}/ai-analysis", headers=auth_header(alice_token)
    )
    assert resp.status_code == 409, resp.text
    assert "进行中" in resp.json()["message"] or "正在" in resp.json()["message"]


# ---------------------------------------------------------------- 正常路径


def test_start_full_flow_inline(client, alice_token):
    _, case_id = _prepared_case(client, alice_token, name="正常路径客户")
    body = _start(client, alice_token, case_id)

    task = body["latest_task"]
    assert task["status"] == "succeeded"
    assert task["analysis_type"] == "full_analysis"
    assert task["stage"] == "done"
    assert task["model_version"] == "local-demo-1"
    assert task["triggered_by"] is not None
    assert task["started_at"] is not None and task["finished_at"] is not None
    assert task["is_demo"] is True  # 演示 Provider OR 演示知识/规则
    assert task["rule_set_version"]  # 规则语料版本快照
    assert task["knowledge_version"]  # 知识版本快照
    assert task["score"] is not None
    assert task["score_formula_version"] == "demo-v1"
    assert task["error"] is None

    version = body["current_version"]
    assert version["layer"] == "generated"
    assert version["parent_version_id"] is None
    assert version["doctor_status"] == "pending"
    assert "医生审核" in version["customer_draft"]

    # 恰好 24 条（8 系统 × 3 维）；有检索依据系统 supported+引用，无依据 insufficient
    explanations = version["explanations"]
    assert len(explanations) == 24
    dims = {"clinical", "functional", "longevity"}
    for system in (
        "liver", "vascular", "gut", "metabolic", "immune",
        "endocrine", "nerve", "musculoskeletal",
    ):
        rows = [e for e in explanations if e["system"] == system]
        assert {e["dimension"] for e in rows} == dims
    supported = [e for e in explanations if e["evidence_status"] == "supported"]
    assert supported, "演示知识库应命中至少一个系统"
    for exp in supported:
        assert exp["citations"]
        cite = exp["citations"][0]
        for field in (
            "source_id", "document_id", "chunk_id", "title", "source_type",
            "version", "page", "section", "quote", "evidence_level", "is_demo",
        ):
            assert cite[field] is not None, field
        assert cite["is_demo"] is True
    for exp in (e for e in explanations if e["evidence_status"] == "insufficient"):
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
    assert len(got["current_version"]["explanations"]) == 24
    assert len(got["tasks"]) == 1


# ---------------------------------------------------------------- 重新分析 / 历史保留


def test_reanalysis_keeps_history(client, alice_token):
    _, case_id = _prepared_case(client, alice_token, name="重析客户")
    first = _start(client, alice_token, case_id)
    second = _start(client, alice_token, case_id)  # 已完成案例可再次分析

    assert second["latest_task"]["id"] != first["latest_task"]["id"]
    assert len(second["tasks"]) == 2  # 历史任务全保留
    # 当前生效版本指向最新任务的 generated 层
    assert second["current_version"]["task_id"] == second["latest_task"]["id"]
    assert second["current_version"]["layer"] == "generated"
    # 同结论同分（评分确定性，D15）
    assert second["latest_task"]["score"] == first["latest_task"]["score"]


# ---------------------------------------------------------------- 失败 / 重试 / 取消


def test_failed_task_retry_succeeds(client, alice_token, monkeypatch):
    _, case_id = _prepared_case(client, alice_token, name="重试客户")

    class _BoomRunner:
        name = "boom"
        model_version = "boom-1"
        is_demo = True

        def run_stage(self, stage, context, feedback=None):
            raise RuntimeError("演示 Provider 故障")

    monkeypatch.setattr(
        "app.ai.runner.get_full_analysis_runner", lambda: _BoomRunner()
    )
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


# ---------------------------------------------------------------- 医生审核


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
    target = generated["explanations"][0]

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
        e for e in edited["explanations"]
        if e["system"] == target["system"]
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
    # 不存在的任务 id → 404
    resp = client.post(
        "/api/v1/ai-analysis/tasks/999999/doctor-review",
        json={"action": "adopt", "reason": "x"},
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 404


# ---------------------------------------------------------------- 权限


def test_ai_endpoints_access_control(client, alice_token, bob_token):
    _, case_id = _prepared_case(client, alice_token, name="越权AI客户")

    assert (
        client.post(f"/api/v1/cases/{case_id}/ai-analysis").status_code == 401
    )
    assert client.get(f"/api/v1/cases/{case_id}/ai-analysis").status_code == 401
    assert (
        client.post(
            f"/api/v1/cases/{case_id}/ai-analysis",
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


# ---------------------------------------------------------------- is_demo 诚实口径（OR 三链）


def test_real_provider_with_demo_knowledge_stays_demo(
    client, alice_token, monkeypatch
):
    """真实 Provider（is_demo=False）+ 演示规则/知识引用 → 任务仍演示态。

    任务 is_demo = Provider 演示 OR 引用知识演示 OR 引用规则演示；知识库
    D05 / 规则 D01~D07 转正前，接入真实 LLM 不改变演示标注。
    """
    class _RealishRunner(ScriptedDemoRunner):
        name = "deepseek"
        model_version = "deepseek-chat"

        @property
        def is_demo(self) -> bool:
            return False  # 真实在线 Provider 语义

    monkeypatch.setattr(
        "app.ai.runner.get_full_analysis_runner", lambda: _RealishRunner()
    )
    _, case_id = _prepared_case(client, alice_token, name="真实Provider客户")
    body = _start(client, alice_token, case_id)

    task = body["latest_task"]
    assert task["status"] == "succeeded"
    assert task["model_version"] == "deepseek-chat"
    assert task["is_demo"] is True  # 演示知识/规则把整体拉回演示态（OR 链）
    assert body["current_version"]["is_demo"] is True
    supported = [
        e for e in body["current_version"]["explanations"]
        if e["evidence_status"] == "supported"
    ]
    assert supported and supported[0]["citations"][0]["is_demo"] is True
