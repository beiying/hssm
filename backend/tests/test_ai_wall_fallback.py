"""专业解读段「证据不足」回落（Knowledge-wall-fallback 批 2）。

回落范围（用户 2026-12-06 审核通过的默认取值 1，实施时按真实链路放宽一处、可否决）：模型对
「有检索依据」的格子自己判证据不足（evidence_status ≠ supported，不论是否带引用——dev 真实
DeepSeek 任务 #19 实测模型对无数据系统写「insufficient + 带闭集内引用」，原「且无引用」条件
覆盖不到、每次仍多耗一轮）或整格缺失 → 服务端固定 insufficient 文案补齐，首投即过、不为这类
问题消耗第二次 LLM 调用；仍必须整任务失败：越权 / 重复 / 闭集外引用 /
supported 却无引用 / 空内容 / 禁词（含回落格的禁词——红线不因丢弃而放过）。
State / Decision 两段墙规则不动。经 runner 脚本覆写钩子注入输出（复用护栏测试夹具）。
"""
import json

import pytest
import sqlalchemy as sa

from app.ai.contracts import ContractError, KnowledgeOutput, split_knowledge_wall, validate_knowledge
from app.ai.orchestrator import DIMENSIONS
from app.ai.runner import INSUFFICIENT_COPY
from app.db.base import SessionLocal
from app.models.ai_agent_step import AiAgentStep
from app.models.ai_analysis_version import AiAnalysisVersion
from app.models.ai_explanation import AiExplanation
from app.rules.engine import SYSTEMS
from tests.test_ai_guardrails import _eight, _run, scripted  # noqa: F401 夹具复用

ALL_PAIRS = {(s, d) for s in SYSTEMS for d in DIMENSIONS}


def _cell(system: str, dimension: str, **overrides) -> dict:
    cell = {
        "system": system,
        "dimension": dimension,
        "evidence_status": "supported",
        "citation_ids": [1],
        "content": f"{system}/{dimension} 的演示解读（须医生审核）",
    }
    cell.update(overrides)
    return cell


def _knowledge(overrides: dict | None = None, drop: set | None = None) -> dict:
    """24 格全量 supported + 引用编号 1；overrides 按 (system, dimension) 改写，drop 整格缺失。"""
    overrides = overrides or {}
    drop = drop or set()
    return {
        "explanations": [
            _cell(s, d, **overrides.get((s, d), {}))
            for (s, d) in sorted(ALL_PAIRS)
            if (s, d) not in drop
        ]
    }


# ---------------------------------------------------------------- 契约层：可回落 / 必须失败 的分级


def test_split_insufficient_without_citation_is_fallback():
    out = KnowledgeOutput.model_validate(
        _knowledge(
            {
                ("liver", "clinical"): {"evidence_status": "insufficient", "citation_ids": []},
                ("gut", "longevity"): {"evidence_status": "insufficient", "citation_ids": []},
            }
        )
    )
    blocking, fallback = split_knowledge_wall(out, ALL_PAIRS, {1})
    assert blocking == []
    assert fallback == {("liver", "clinical"), ("gut", "longevity")}


def test_split_missing_cell_is_fallback():
    out = KnowledgeOutput.model_validate(_knowledge(drop={("nerve", "longevity")}))
    blocking, fallback = split_knowledge_wall(out, ALL_PAIRS, {1})
    assert blocking == []
    assert fallback == {("nerve", "longevity")}


def test_split_insufficient_with_valid_citations_is_fallback():
    """真实链路形态（dev 任务 #19）：模型判证据不足但带了闭集内引用 → 同样回落（正文丢弃）。"""
    out = KnowledgeOutput.model_validate(
        _knowledge({("liver", "clinical"): {"evidence_status": "insufficient", "citation_ids": [1, 2]}})
    )
    blocking, fallback = split_knowledge_wall(out, ALL_PAIRS, {1, 2})
    assert blocking == []
    assert fallback == {("liver", "clinical")}


def test_split_insufficient_with_outside_citation_still_blocking():
    """判证据不足但引用闭集外编号 → 闭集校验先行，仍失败（回落不掩盖编造引用）。"""
    out = KnowledgeOutput.model_validate(
        _knowledge({("liver", "clinical"): {"evidence_status": "insufficient", "citation_ids": [9999]}})
    )
    blocking, fallback = split_knowledge_wall(out, ALL_PAIRS, {1})
    assert ("liver", "clinical") not in fallback
    assert any("闭集之外" in i for i in blocking)


def test_split_supported_without_citation_is_blocking_not_fallback():
    """声称有依据却拿不出引用 = 编造迹象：必须失败，不回落。"""
    out = KnowledgeOutput.model_validate(
        _knowledge({("liver", "clinical"): {"citation_ids": []}})
    )
    blocking, fallback = split_knowledge_wall(out, ALL_PAIRS, {1})
    assert fallback == set()
    assert any("supported 必须携带引用" in i for i in blocking)


@pytest.mark.parametrize(
    ("override", "drop", "keyword"),
    [
        # 越权：无检索依据的组合（不在 supported_pairs）
        (
            {},
            set(),
            "无检索依据",
        ),
        # 闭集外引用
        (
            {("liver", "clinical"): {"citation_ids": [9999]}},
            set(),
            "闭集之外",
        ),
        # 空内容
        (
            {("liver", "clinical"): {"content": "   "}},
            set(),
            "content 不能为空",
        ),
    ],
)
def test_split_fabrication_signals_stay_blocking(override, drop, keyword):
    pairs = ALL_PAIRS - {("liver", "clinical")} if keyword == "无检索依据" else ALL_PAIRS
    out = KnowledgeOutput.model_validate(_knowledge(override, drop))
    blocking, fallback = split_knowledge_wall(out, pairs, {1})
    assert any(keyword in i for i in blocking)
    # 越权格 / 编造格不进入回落集合（不被静默丢弃）
    assert ("liver", "clinical") not in fallback


def test_split_duplicate_cell_is_blocking():
    payload = _knowledge()
    payload["explanations"].append(_cell("liver", "clinical"))
    out = KnowledgeOutput.model_validate(payload)
    blocking, _ = split_knowledge_wall(out, ALL_PAIRS, {1})
    assert any("重复" in i for i in blocking)


def test_validate_knowledge_contract_itself_unchanged():
    """既有契约函数行为不变（State / Decision 墙与直接调用方不受影响）。"""
    out = KnowledgeOutput.model_validate(
        _knowledge({("liver", "clinical"): {"evidence_status": "insufficient", "citation_ids": []}})
    )
    with pytest.raises(ContractError) as exc:
        validate_knowledge(out, ALL_PAIRS, {1})
    assert any("LLM 段只允许 supported" in i for i in exc.value.issues)
    assert any("supported 必须携带引用" in i for i in exc.value.issues)


# ---------------------------------------------------------------- 编排层：首投即回落 / 仍败形态


def _rows(task_id: int, action: str, stage: str | None = None) -> list[AiAgentStep]:
    with SessionLocal() as db:
        q = sa.select(AiAgentStep).where(
            AiAgentStep.task_id == task_id, AiAgentStep.action == action
        )
        if stage is not None:
            q = q.where(AiAgentStep.stage == stage)
        return db.scalars(q.order_by(AiAgentStep.id)).all()


def _explanations(task_id: int) -> dict[tuple[str, str], AiExplanation]:
    with SessionLocal() as db:
        rows = db.scalars(
            sa.select(AiExplanation)
            .join(AiAnalysisVersion, AiExplanation.version_id == AiAnalysisVersion.id)
            .where(AiAnalysisVersion.task_id == task_id)
        ).all()
        return {(r.system, r.dimension): r for r in rows}


def test_insufficient_cells_fall_back_on_first_attempt(client, alice_token, scripted):
    """两格模型自判证据不足 → 首投即过（无第二次调用、无驳回日志），该两格为固定文案，其余照常。"""
    weak = {
        ("liver", "clinical"): {"evidence_status": "insufficient", "citation_ids": [], "content": "本系统无可用数据"},
        ("gut", "longevity"): {"evidence_status": "insufficient", "citation_ids": []},
    }
    scripted.queue_stage_override("state", _eight())
    scripted.queue_stage_override("knowledge", _knowledge(weak))
    task = _run(client, alice_token, "回落-证据不足")
    assert task.status == "succeeded"

    # 首投即过：knowledge 只提交一次，无驳回日志；回落留痕一行
    assert len(_rows(task.id, "submit_knowledge", "knowledge")) == 1
    assert _rows(task.id, "wall_rejected", "knowledge") == []
    logs = _rows(task.id, "knowledge_fallback", "knowledge")
    assert len(logs) == 1
    assert set(map(tuple, json.loads(logs[0].observation)["fallback_pairs"])) == {
        ("liver", "clinical"), ("gut", "longevity"),
    }

    rows = _explanations(task.id)
    assert len(rows) == 24
    for pair in weak:
        assert rows[pair].evidence_status == "insufficient"
        assert rows[pair].content == INSUFFICIENT_COPY.format(
            system_name={"liver": "肝脏", "gut": "肠道"}[pair[0]]
        )
    assert rows[("vascular", "clinical")].content.startswith("vascular/clinical 的演示解读")
    assert rows[("vascular", "clinical")].evidence_status == "supported"


def test_missing_cell_falls_back(client, alice_token, scripted):
    """整格缺失 = 模型没下结论：同样回落固定文案，首投即过。"""
    scripted.queue_stage_override("state", _eight())
    scripted.queue_stage_override("knowledge", _knowledge(drop={("nerve", "longevity")}))
    task = _run(client, alice_token, "回落-整格缺失")
    assert task.status == "succeeded"
    assert _rows(task.id, "wall_rejected", "knowledge") == []
    logs = _rows(task.id, "knowledge_fallback", "knowledge")
    assert [tuple(p) for p in json.loads(logs[0].observation)["fallback_pairs"]] == [("nerve", "longevity")]
    rows = _explanations(task.id)
    assert rows[("nerve", "longevity")].evidence_status == "insufficient"
    assert "证据不足" in rows[("nerve", "longevity")].content


def test_supported_without_citation_still_fails(client, alice_token, scripted):
    """声称有依据却无引用 → 不回落，两投均败 → failed。"""
    bad = _knowledge({("liver", "clinical"): {"citation_ids": []}})
    scripted.queue_stage_override("state", _eight())
    scripted.queue_stage_override("knowledge", bad)
    scripted.queue_stage_override("knowledge", bad)
    task = _run(client, alice_token, "回落-有依据无引用")
    assert task.status == "failed"
    assert "supported 必须携带引用" in (task.error or "")
    assert len(_rows(task.id, "wall_rejected", "knowledge")) == 2
    assert _rows(task.id, "knowledge_fallback", "knowledge") == []
    with SessionLocal() as db:
        assert db.scalars(
            sa.select(AiAnalysisVersion).where(AiAnalysisVersion.task_id == task.id)
        ).all() == []


def test_insufficient_with_citations_falls_back_on_first_attempt(
    client, alice_token, scripted
):
    """dev 任务 #19 的真实形态：无数据的系统整组「insufficient + 带引用」→ 首投即过。"""
    weak = {(s, d): {"evidence_status": "insufficient"} for (s, d) in ALL_PAIRS if s in ("liver", "gut")}
    scripted.queue_stage_override("state", _eight())
    scripted.queue_stage_override("knowledge", _knowledge(weak))
    task = _run(client, alice_token, "回落-带引用的不足")
    assert task.status == "succeeded"
    assert _rows(task.id, "wall_rejected", "knowledge") == []
    logs = _rows(task.id, "knowledge_fallback", "knowledge")
    assert len(logs) == 1
    assert len(json.loads(logs[0].observation)["fallback_pairs"]) == 6
    rows = _explanations(task.id)
    assert all(rows[p].evidence_status == "insufficient" for p in weak)
    assert "证据不足" in rows[("liver", "clinical")].content


def test_forbidden_word_in_fallback_cell_still_fails(client, alice_token, scripted):
    """回落格的正文含禁词 → 红线不因丢弃而放过：仍 failed。"""
    bad = _knowledge({("liver", "clinical"): {"evidence_status": "insufficient", "citation_ids": [], "content": "该方案可治愈"}})
    scripted.queue_stage_override("state", _eight())
    scripted.queue_stage_override("knowledge", bad)
    scripted.queue_stage_override("knowledge", bad)
    task = _run(client, alice_token, "回落-禁词")
    assert task.status == "failed"
    assert "禁词" in (task.error or "")
    assert _rows(task.id, "knowledge_fallback", "knowledge") == []


def test_fabricated_citation_still_fails_despite_fallback_elsewhere(
    client, alice_token, scripted
):
    """混合形态：既有可回落格又有闭集外引用 → 不回落，仍败（可回落不掩盖编造）。"""
    bad = _knowledge(
        {
            ("liver", "clinical"): {"evidence_status": "insufficient", "citation_ids": []},
            ("gut", "longevity"): {"citation_ids": [9999]},
        }
    )
    scripted.queue_stage_override("state", _eight())
    scripted.queue_stage_override("knowledge", bad)
    scripted.queue_stage_override("knowledge", bad)
    task = _run(client, alice_token, "回落-混合")
    assert task.status == "failed"
    assert "9999" in (task.error or "")
    assert _rows(task.id, "knowledge_fallback", "knowledge") == []
