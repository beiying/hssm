"""full_analysis 端到端（AI-triple-engine）：新统一入口 → 脚本化演示 runner →
四表落库（source='ai'）→ 确定性评分 → 轨迹留痕 → 旧五页 GET 自动显示 AI 结论。

conftest 钉 AI_PROVIDER=local_demo + AI_WORKER_MODE=inline：同步完成、离线
可复现；真实 DeepSeek 路径归 dev 库端到端（任务卡完成定义）。
"""
import sqlalchemy as sa

from app.db.base import SessionLocal
from app.models.ai_agent_step import AiAgentStep
from app.models.ai_analysis_task import AiAnalysisTask
from app.models.intervention_result import InterventionResult
from app.models.risk_result import RiskResult
from app.models.system_state_result import SystemStateResult
from tests.conftest import auth_header
from tests.test_state_api import _make_calculable, _setup_case


def _start(client, token, case_id):
    return client.post(
        f"/api/v1/cases/{case_id}/ai-analysis", headers=auth_header(token)
    )


def _full_task(case_id: int) -> AiAnalysisTask:
    with SessionLocal() as db:
        task = db.scalar(
            sa.select(AiAnalysisTask)
            .where(
                AiAnalysisTask.case_id == case_id,
                AiAnalysisTask.analysis_type == "full_analysis",
            )
            .order_by(AiAnalysisTask.id.desc())
            .limit(1)
        )
        assert task is not None
        db.refresh(task)
        return task


def _run_full(client, token, name="AI分析客户") -> tuple[int, AiAnalysisTask]:
    _, case_id = _setup_case(client, token, name=name)
    _make_calculable(client, token, case_id)
    resp = _start(client, token, case_id)
    assert resp.status_code == 200, resp.text
    return case_id, _full_task(case_id)


# ---------------------------------------------------------------- 端到端四表落库


def test_full_analysis_end_to_end(client, alice_token):
    case_id, task = _run_full(client, alice_token)
    assert task.status == "succeeded"
    assert task.stage == "done"
    assert task.score is not None and 0 <= task.score <= 100
    assert task.score_formula_version == "demo-v1"
    assert task.is_demo is True  # 演示 Provider OR 演示知识/规则

    # 任务快照：输入（指标+文字+基本信息）与三段原始输出可回放
    snap = task.input_snapshot or {}
    assert snap.get("indicators") and snap.get("basic_info", {}).get("gender")
    assert task.raw_state and task.raw_decision and task.raw_knowledge
    assert task.token_usage  # 用量留痕

    with SessionLocal() as db:
        # State：八系统 AI 行（source='ai' + is_demo 传播）
        state_rows = db.scalars(
            sa.select(SystemStateResult).where(
                SystemStateResult.case_id == case_id
            )
        ).all()
        assert len(state_rows) == 8
        assert all(r.source == "ai" and r.ai_task_id == task.id for r in state_rows)
        assert all(r.is_demo is True for r in state_rows)
        assert all(r.execution_id is None for r in state_rows)

        # Risk：白名单逐类 AI 行
        risk_rows = db.scalars(
            sa.select(RiskResult).where(RiskResult.case_id == case_id)
        ).all()
        assert risk_rows and all(
            r.source == "ai" and r.ai_task_id == task.id for r in risk_rows
        )
        levels = {r.level for r in risk_rows if r.status == "assessed"}
        assert levels <= {"no_elevation", "low", "moderate", "high"}

        # Intervention：五类 AI 行
        iv_rows = db.scalars(
            sa.select(InterventionResult).where(
                InterventionResult.case_id == case_id
            )
        ).all()
        assert len(iv_rows) == 5
        assert all(r.source == "ai" for r in iv_rows)

        # 轨迹：三阶段逐轮留痕
        steps = db.scalars(
            sa.select(AiAgentStep).where(AiAgentStep.task_id == task.id)
        ).all()
        stages = {s.stage for s in steps}
        assert {"state", "decision", "knowledge"} <= stages


def test_full_analysis_old_pages_show_ai_results(client, alice_token):
    """完成后旧五页 GET 自动显示 AI 结论（零前端改动即刻端到端）。"""
    case_id, task = _run_full(client, alice_token, name="旧页联动客户")

    state = client.get(
        f"/api/v1/cases/{case_id}/state", headers=auth_header(alice_token)
    ).json()
    assert state["calculated"] is True
    assert len(state["systems"]) == 8
    assert all(s.get("source") == "ai" for s in state["systems"])

    risk = client.get(
        f"/api/v1/cases/{case_id}/risk", headers=auth_header(alice_token)
    ).json()
    assert risk["calculated"] is True
    assert risk["results"]

    iv = client.get(
        f"/api/v1/cases/{case_id}/interventions",
        headers=auth_header(alice_token),
    ).json()
    assert iv["calculated"] is True
    assert len(iv["categories"]) == 5

    ai = client.get(
        f"/api/v1/cases/{case_id}/ai-analysis",
        headers=auth_header(alice_token),
    ).json()
    assert ai["analyzed"] is True
    assert len(ai["current_version"]["explanations"]) == 24  # 8 系统 × 3 维
    supported = [
        e for e in ai["current_version"]["explanations"]
        if e["evidence_status"] == "supported"
    ]
    assert supported and all(e["citations"] for e in supported)


def test_full_analysis_score_deterministic_across_runs(client, alice_token):
    _, case_id = _setup_case(client, alice_token, name="评分确定客户")
    _make_calculable(client, token := alice_token, case_id)
    assert _start(client, alice_token, case_id).status_code == 200
    first = _full_task(case_id)
    assert first.status == "succeeded"
    # 再次分析（无进行中任务）：同结论同分
    resp = _start(client, alice_token, case_id)
    assert resp.status_code == 200, resp.text
    second = _full_task(case_id)
    assert second.status == "succeeded"
    assert second.score == first.score


# ---------------------------------------------------------------- 门禁与权限


def test_full_analysis_gate_without_calculable_data(client, alice_token):
    """无已确认指标 → 409（一次 AI 分析的唯一前置：指标校验完成）。"""
    _, case_id = _setup_case(client, alice_token, name="无数据客户")
    resp = _start(client, alice_token, case_id)
    assert resp.status_code == 409
    assert "校验" in resp.json()["message"]


def test_full_analysis_inflight_conflict(client, alice_token):
    """进行中任务禁止重复启动（同 G6 语义）。"""
    _, case_id = _setup_case(client, alice_token, name="并发客户")
    _make_calculable(client, alice_token, case_id)
    assert _start(client, alice_token, case_id).status_code == 200
    # inline 模式下任务已同步完成，人为构造 in-flight：置回 running
    with SessionLocal() as db:
        task = db.scalar(
            sa.select(AiAnalysisTask)
            .where(AiAnalysisTask.case_id == case_id)
            .order_by(AiAnalysisTask.id.desc())
            .limit(1)
        )
        task.status = "running"
        db.commit()
    resp = _start(client, alice_token, case_id)
    assert resp.status_code == 409


def test_full_analysis_cross_user_404(client, alice_token, bob_token):
    """数据隔离沿用 G1 语义：他人案例一律 404。"""
    _, case_id = _setup_case(client, alice_token, name="归属客户")
    resp = client.post(
        f"/api/v1/cases/{case_id}/ai-analysis", headers=auth_header(bob_token)
    )
    assert resp.status_code == 404
    # 查询侧同样 404（任务级归属经 case 校验）
    resp_get = client.get(
        f"/api/v1/cases/{case_id}/ai-analysis", headers=auth_header(bob_token)
    )
    assert resp_get.status_code == 404
