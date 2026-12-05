"""校验墙驳回日志（Knowledge-wall-fallback 批 1，零行为变化）。

三段墙每次驳回均在 ai_agent_steps 追加一行 action='wall_rejected'：
observation 存完整问题清单 JSON（{"attempt": 投数, "issues": [...]}），turn 紧随被驳回
那一投的最后一步；任务成败、重试次数、落库时序逐字不变。
经 runner 脚本覆写钩子注入对抗输出（复用护栏测试的夹具）。
"""
import json

import sqlalchemy as sa

from app.ai.corpus import load_risk_whitelist
from app.db.base import SessionLocal
from app.models.ai_agent_step import AiAgentStep
from tests.test_ai_guardrails import _eight, _run, scripted  # noqa: F401 夹具复用

WALL = "wall_rejected"


def _wall_rows(task_id: int, stage: str | None = None) -> list[AiAgentStep]:
    with SessionLocal() as db:
        q = sa.select(AiAgentStep).where(
            AiAgentStep.task_id == task_id, AiAgentStep.action == WALL
        )
        if stage is not None:
            q = q.where(AiAgentStep.stage == stage)
        return db.scalars(q.order_by(AiAgentStep.id)).all()


# ---------------------------------------------------------------- 落库形态


def test_wall_rejection_logged_once_when_retry_succeeds(
    client, alice_token, scripted
):
    """首投条数不符被驳回 → 重试成功：恰一行驳回日志，投数 1，turn 紧随该投最后一步。"""
    scripted.queue_stage_override("state", {"systems": _eight()["systems"][:7]})
    scripted.queue_stage_override("state", _eight())
    task = _run(client, alice_token, "墙日志-重试成功")
    assert task.status == "succeeded"  # 行为零变化

    rows = _wall_rows(task.id)
    assert len(rows) == 1
    row = rows[0]
    assert row.stage == "state"
    payload = json.loads(row.observation)
    assert payload["attempt"] == 1
    # 该投的完整问题清单（条数不符 → 两条：条数 + 缺少的系统），逐项与墙一致
    assert payload["issues"] == [
        "State 段必须恰好 8 条，实际 7 条",
        "State 段缺少系统：musculoskeletal",
    ]
    assert row.turn >= 1
    # turn = 被驳回那一投最后一步的 turn + 1（与该投步骤同一编号空间，读轨迹时紧随其后）
    with SessionLocal() as db:
        last_turn_before = db.scalar(
            sa.select(sa.func.max(AiAgentStep.turn)).where(
                AiAgentStep.task_id == task.id,
                AiAgentStep.stage == "state",
                AiAgentStep.id < row.id,
            )
        )
    assert row.turn == last_turn_before + 1


def test_wall_exhaustion_logs_both_attempts(client, alice_token, scripted):
    """两投均败 → 两行日志（投数 1、2）；第二行的问题清单 = 任务错误信息里的清单。"""
    bad = {"systems": _eight()["systems"][:7]}
    scripted.queue_stage_override("state", bad)
    scripted.queue_stage_override("state", bad)
    task = _run(client, alice_token, "墙日志-耗尽")
    assert task.status == "failed"  # 行为零变化
    assert task.error and "已重试一次" in task.error

    rows = _wall_rows(task.id, "state")
    assert [json.loads(r.observation)["attempt"] for r in rows] == [1, 2]
    # 错误信息「阶段 state 输出未通过校验（已重试一次）：a；b」的清单与第二投日志逐项一致
    error_issues = task.error.split("：", 1)[1].split("；")
    assert json.loads(rows[1].observation)["issues"] == error_issues


def test_knowledge_rejection_logs_every_cell(client, alice_token, scripted):
    """Knowledge 段引用闭集外编号 → 每格一条问题，清单完整落库（不受轨迹 2000 字截断影响）。"""
    systems = [s["system"] for s in _eight()["systems"]]
    fabricated = {
        "explanations": [
            {
                "system": s,
                "dimension": d,
                "content": "演示",
                "evidence_status": "supported",
                "citation_ids": [9999],
            }
            for s in systems
            for d in ("clinical", "functional", "longevity")
        ]
    }
    scripted.queue_stage_override("state", _eight())
    scripted.queue_stage_override("knowledge", fabricated)
    scripted.queue_stage_override("knowledge", fabricated)
    task = _run(client, alice_token, "墙日志-引用编造")
    assert task.status == "failed"

    rows = _wall_rows(task.id, "knowledge")
    assert len(rows) == 2
    issues = json.loads(rows[1].observation)["issues"]
    assert len(issues) >= 1
    assert all("9999" in i for i in issues)
    # 与错误信息清单逐项一致（完整、未截断）
    assert issues == task.error.split("：", 1)[1].split("；")


def test_decision_rejection_logged(client, alice_token, scripted):
    """Decision 段禁词被驳回 → 两行日志，问题含「禁词」；三段通用。"""
    with SessionLocal() as db:
        whitelist = load_risk_whitelist(db)
    with_words = {
        "risks": [
            {
                "risk_code": code,
                "status": "evidence_insufficient",
                "level": None,
                "rule_refs": [],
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
                "clinical",
                "lifestyle",
                "nutrition",
                "physical_recovery",
                "precision_antiaging",
            )
        ],
    }
    scripted.queue_stage_override("state", _eight())
    scripted.queue_stage_override("decision", with_words)
    scripted.queue_stage_override("decision", with_words)
    task = _run(client, alice_token, "墙日志-决策禁词")
    assert task.status == "failed"

    rows = _wall_rows(task.id, "decision")
    assert len(rows) == 2
    assert all("禁词" in i for i in json.loads(rows[0].observation)["issues"])
    # State 段首投即过：无驳回日志
    assert _wall_rows(task.id, "state") == []
