"""Agent 护栏与输出校验墙对抗测试（AI-triple-engine）。

墙语义：结构违规带纠正重试一次 → 仍败任务 failed（诚实失败不静默降级）；
护栏：轮次上限 / token 预算 / 工具白名单全只读；禁词为代码层红线。
经 runner 脚本覆写钩子注入对抗输出（local_demo 扩展可编排轨迹）。
"""
import pytest

from app.ai import runner as runner_mod
from app.ai.contracts import ALLOWED_TOOLS
from app.db.base import SessionLocal
from app.models.ai_analysis_task import AiAnalysisTask
from app.models.system_state_result import SystemStateResult
from tests.conftest import auth_header
from tests.test_state_api import _make_calculable, _setup_case

import sqlalchemy as sa


@pytest.fixture()
def scripted():
    """脚本覆写钩子：用例内编排各段输出，退出即清理（防跨用例泄漏）。"""
    runner_mod.clear_script_overrides()
    yield runner_mod
    runner_mod.clear_script_overrides()


def _eight(state_value="stable", **per_system) -> dict:
    systems = ("liver", "vascular", "gut", "metabolic", "immune",
               "endocrine", "nerve", "musculoskeletal")
    return {
        "systems": [
            {
                "system": s,
                "state": per_system.get(s, state_value),
                "rule_refs": [],
                "unassessed_reason": (
                    "no_input" if per_system.get(s, state_value) is None else None
                ),
            }
            for s in systems
        ]
    }


def _run(client, token, name) -> AiAnalysisTask:
    _, case_id = _setup_case(client, token, name=name)
    _make_calculable(client, token, case_id)
    resp = client.post(
        f"/api/v1/cases/{case_id}/ai-analysis", headers=auth_header(token)
    )
    assert resp.status_code == 200, resp.text
    with SessionLocal() as db:
        task = db.scalar(
            sa.select(AiAnalysisTask)
            .where(AiAnalysisTask.case_id == case_id)
            .order_by(AiAnalysisTask.id.desc())
            .limit(1)
        )
        db.refresh(task)
        return task


# ---------------------------------------------------------------- 校验墙：重试一次 → 仍败 failed


def test_wall_retry_once_then_success(client, alice_token, scripted):
    """首轮 State 条数不符 → 带纠正重试 → 第二轮合法 → 任务成功。"""
    scripted.queue_stage_override("state", {"systems": _eight()["systems"][:7]})
    scripted.queue_stage_override("state", _eight())
    task = _run(client, alice_token, "墙重试客户")
    assert task.status == "succeeded"
    from app.models.ai_agent_step import AiAgentStep

    with SessionLocal() as db:
        state_steps = db.scalars(
            sa.select(AiAgentStep).where(
                AiAgentStep.task_id == task.id, AiAgentStep.stage == "state"
            )
        ).all()
        assert len(state_steps) >= 2  # 两轮尝试均有留痕


def test_wall_retry_exhausted_fails_task(client, alice_token, scripted):
    """两次均违规 → failed，错误如实记录，四表零写入。"""
    bad = {"systems": _eight()["systems"][:7]}  # 恰好 7 条：条数不符
    scripted.queue_stage_override("state", bad)
    scripted.queue_stage_override("state", bad)
    task = _run(client, alice_token, "墙耗尽客户")
    assert task.status == "failed"
    assert task.error and "State" in task.error
    with SessionLocal() as db:
        rows = db.scalars(
            sa.select(SystemStateResult).where(
                SystemStateResult.case_id == task.case_id
            )
        ).all()
        assert rows == []  # 校验未全过不落库（流水线统一落库）


def test_citation_fabrication_rejected(client, alice_token, scripted):
    """Knowledge 段引用编造（闭集外编号 9999）→ 重试仍编造 → failed。"""
    scripted.queue_stage_override("state", _eight())
    fabricated = {
        "explanations": [
            {
                "system": "liver", "dimension": "clinical",
                "content": "演示", "evidence_status": "supported",
                "citation_ids": [9999],
            }
        ]
    }
    scripted.queue_stage_override("knowledge", fabricated)
    scripted.queue_stage_override("knowledge", fabricated)
    task = _run(client, alice_token, "引用编造客户")
    assert task.status == "failed"
    assert "9999" in (task.error or "")


def test_forbidden_word_fails_task_despite_valid_structure(
    client, alice_token, scripted
):
    """禁词出现在 Decision 解释 → 结构合法仍拒（代码层红线不随模板可改）。"""
    from app.ai.corpus import load_risk_whitelist

    with SessionLocal() as db:
        whitelist = load_risk_whitelist(db)
    scripted.queue_stage_override("state", _eight())
    with_words = {
        "risks": [
            {
                "risk_code": code, "status": "evidence_insufficient",
                "level": None, "rule_refs": [],
                "explanation": "该段说明含有禁词「治愈」字样",
            }
            for code in whitelist
        ],
        "interventions": [
            {
                "category": cat,
                "status": "no_recommendation",
                "empty_reason": "no_match",
                "items": [],
            }
            for cat in (
                "clinical", "lifestyle", "nutrition",
                "physical_recovery", "precision_antiaging",
            )
        ],
    }
    scripted.queue_stage_override("decision", with_words)
    scripted.queue_stage_override("decision", with_words)
    task = _run(client, alice_token, "禁词客户")
    assert task.status == "failed"
    assert "禁词" in (task.error or "")


# ---------------------------------------------------------------- 护栏


def test_turn_limit_exceeded_fails(client, alice_token, scripted):
    """单阶段轮次超上限 → failed 如实记录（护栏不静默截断）。"""
    scripted.queue_stage_override(
        "state",
        {"output": _eight(),
         "steps": [{"thought": f"第{i}轮", "action": "load_rules",
                    "observation": "ok"} for i in range(50)]},
    )
    task = _run(client, alice_token, "轮次超限客户")
    assert task.status == "failed"
    assert "轮次" in (task.error or "")


def test_token_budget_exceeded_fails(client, alice_token, scripted):
    """单任务 token 预算超限 → failed 如实记录。"""
    scripted.queue_stage_override(
        "state", {"output": _eight(), "usage": {"total_tokens": 99_999_999}}
    )
    task = _run(client, alice_token, "预算超限客户")
    assert task.status == "failed"
    assert "预算" in (task.error or "")


def test_tool_whitelist_all_readonly():
    """工具白名单：七工具全只读/纯函数；两条 runner 暴露面不得超出白名单。"""
    assert set(ALLOWED_TOOLS) == {
        "get_case_context", "load_rules", "search_knowledge", "compute_score",
        "submit_state", "submit_decision", "submit_knowledge",
    }
    from app.ai.pydantic_agent import PydanticAIRunner
    from app.ai.runner import ScriptedDemoRunner

    for exposed in (
        ScriptedDemoRunner().tool_names,
        PydanticAIRunner.tool_names,
    ):
        assert set(exposed) <= set(ALLOWED_TOOLS)


def test_script_override_error_propagates_as_failure(
    client, alice_token, scripted
):
    """脚本注入异常（模拟 Provider 网络错）→ 任务 failed 不向上抛。"""
    scripted.queue_stage_override("state", {"error": "模拟 Provider 崩溃"})
    task = _run(client, alice_token, "异常注入客户")
    assert task.status == "failed"
    assert "模拟 Provider 崩溃" in (task.error or "")
