"""三引擎 Prompt v3 调优（卡 C 批 1）。

v3 三段 system 文本约束（八枚举码且不得用中文名 / 未提供规则码时 rule_refs 空数组 / 有结论优先引
对应子类规则型材料 / Knowledge 条数等于待解释组合数 / 模式无关 / citation_ids 接地）；v2 冻结文本
与 v3 逐 key 不同、与 0014 种子源逐字相同；search_knowledge 工具说明列枚举码且未知系统返回提示
（合法值行为不变）；墙纠正文案在未提供规则码时指明 citation_ids 通路、rule 模式文案逐字不变。
"""
import json

import pytest

from app.ai import prompts
from app.ai.contracts import _issues_for_rule_refs
from app.ai import pydantic_agent
from app.ai.runner import STAGE_KNOWLEDGE, StageContext
from app.core.config import get_settings
from app.rules.engine import SYSTEMS

SYSTEM_KEYS = (
    "full_analysis_state_system",
    "full_analysis_decision_system",
    "full_analysis_knowledge_system",
)
USER_KEYS = (
    "full_analysis_state_user",
    "full_analysis_decision_user",
    "full_analysis_knowledge_user",
)


# ---------------------------------------------------------------- v3 文本约束


def test_v3_state_prompt_lists_enum_codes_and_forbids_chinese_names():
    text = prompts.FULL_STATE_SYSTEM
    for code in SYSTEMS:
        assert code in text, code
    assert "不得用中文名" in text


def test_v3_state_and_decision_require_empty_rule_refs_when_no_rule_codes():
    for text in (prompts.FULL_STATE_SYSTEM, prompts.FULL_DECISION_SYSTEM):
        assert "rule_refs" in text and "空数组" in text
        assert "未提供规则码" in text
        assert "ref:N" in text  # 点名 task #11 首投的错填形态


def test_v3_prompts_prefer_matching_rule_kind():
    assert "rule_state" in prompts.FULL_STATE_SYSTEM and "优先引用" in prompts.FULL_STATE_SYSTEM
    assert "rule_risk" in prompts.FULL_DECISION_SYSTEM
    assert "rule_intervention" in prompts.FULL_DECISION_SYSTEM and "优先引用" in prompts.FULL_DECISION_SYSTEM
    # 不替医学口径背书：不宣称规则型材料「权威」
    for text in (prompts.FULL_STATE_SYSTEM, prompts.FULL_DECISION_SYSTEM):
        assert "权威" not in text


def test_v3_knowledge_prompt_requires_full_coverage():
    text = prompts.FULL_KNOWLEDGE_SYSTEM
    assert "待解释组合" in text and "条数" in text and "不得省略" in text
    assert "枚举码" in text


def test_v3_prompts_stay_mode_agnostic_and_citation_grounded():
    for text in (prompts.FULL_STATE_SYSTEM, prompts.FULL_DECISION_SYSTEM,
                 prompts.FULL_KNOWLEDGE_SYSTEM):
        assert "citation_ids" in text
        assert "不得编造" in text
        assert "装载规则码闭集" not in text
        assert "rule_corpus" not in text and "knowledge_only" not in text
    assert "no_rule_hit" in prompts.FULL_STATE_SYSTEM
    assert "evidence_insufficient" in prompts.FULL_DECISION_SYSTEM
    assert "no_match" in prompts.FULL_DECISION_SYSTEM
    assert "依据材料" in prompts.FULL_KNOWLEDGE_SYSTEM


# ---------------------------------------------------------------- v2 冻结与种子源


def test_v2_frozen_prompts_differ_from_v3_and_match_seed_sources():
    """0014 种子源 FULL_SYSTEM_PROMPTS = 冻结 v2（全新库不会把 v3 当 v2 种入）；
    0015 种子源 FULL_SYSTEM_PROMPTS_V3 = 代码默认 v3；user 模板三代不变。"""
    for key in SYSTEM_KEYS:
        assert prompts.FULL_PROMPTS_V2[key] != prompts.FULL_PROMPTS[key]
        assert prompts.FULL_SYSTEM_PROMPTS[key] == prompts.FULL_PROMPTS_V2[key]
        assert prompts.FULL_SYSTEM_PROMPTS_V3[key] == prompts.FULL_PROMPTS[key]
    for key in USER_KEYS:
        assert prompts.FULL_PROMPTS_V2[key] == prompts.FULL_PROMPTS[key] == "{{context_json}}"
    assert set(prompts.FULL_SYSTEM_PROMPTS_V3) == set(SYSTEM_KEYS)
    # v2 冻结文本保留 v2 时期的约束（防手改）
    assert "rule_refs 只能引用上下文实际提供的规则码" in prompts.FULL_PROMPTS_V2[
        "full_analysis_state_system"
    ]


# ---------------------------------------------------------------- search_knowledge 工具


@pytest.fixture()
def runner(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-test-only")
    get_settings.cache_clear()
    try:
        yield pydantic_agent.PydanticAIRunner()
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()


def _ctx():
    return StageContext(
        stage=STAGE_KNOWLEDGE, prompts={},
        case_digest={"indicators": [], "text_blocks": [], "basic_info": {}},
        rule_payload={}, risk_whitelist=["HUA"],
        knowledge_view={"liver": [{"ref": 1, "kind": "literature", "title": "文献"}]},
    )


def _capture_requests(monkeypatch, submit_args):
    from pydantic_ai.messages import ModelResponse, ToolCallPart
    from pydantic_ai.models.function import FunctionModel

    seen: list = []

    def fake(messages, info):
        seen.append(list(messages))
        return ModelResponse(parts=[
            ToolCallPart(info.output_tools[0].name, submit_args)
        ])

    monkeypatch.setattr(
        pydantic_agent, "OpenAIChatModel", lambda *a, **kw: FunctionModel(fake)
    )
    return seen


@pytest.mark.parametrize("configured", [None, "库内激活的状态系统提示词"])
def test_run_stage_sends_system_prompt_to_model(runner, monkeypatch, configured):
    seen = _capture_requests(monkeypatch, {"systems": [
        {"system": s, "unassessed_reason": "no_input"} for s in SYSTEMS
    ]})
    ctx = StageContext(
        stage="state",
        prompts={"system": configured} if configured else {},
        case_digest={"indicators": [], "text_blocks": [], "basic_info": {}},
        rule_payload={}, risk_whitelist=[], knowledge_view={},
    )
    runner.run_stage("state", ctx)
    expected = configured or prompts.FULL_STATE_SYSTEM
    assert seen and all(
        msgs[-1].instructions == expected for msgs in seen
    )


def test_search_knowledge_docstring_lists_enum_codes(runner):
    doc = runner._tool_search_knowledge(_ctx()).__doc__
    for code in SYSTEMS:
        assert code in doc, code


def test_search_knowledge_known_system_unchanged_and_unknown_hints(runner):
    tool = runner._tool_search_knowledge(_ctx())
    assert json.loads(tool("liver")) == [{"ref": 1, "kind": "literature", "title": "文献"}]
    assert tool("gut") == "[]"  # 合法系统无片段：行为不变
    out = json.loads(tool("代谢系统"))  # 未知系统：返回提示而非静默空数组
    assert "error" in out and "metabolic" in out["error"] and "代谢系统" in out["error"]


# ---------------------------------------------------------------- 墙纠正文案


def test_rule_refs_wall_message_points_to_citation_ids_when_no_rule_codes():
    issues = _issues_for_rule_refs(["ref:1 代谢系统：尿酸高于参考上限"], set(), "metabolic")
    assert len(issues) == 1
    assert "空数组" in issues[0] and "citation_ids" in issues[0]
    assert "ref:1 代谢系统" in issues[0]  # 原样回显错填内容便于定位


def test_rule_refs_wall_message_unchanged_in_rule_mode():
    assert _issues_for_rule_refs(["NOT-A-CODE"], {"VASC-TC-ELEV"}, "metabolic") == [
        "metabolic 引用了装载规则码闭集之外的规则：NOT-A-CODE"
    ]
    assert _issues_for_rule_refs(["VASC-TC-ELEV"], {"VASC-TC-ELEV"}, "metabolic") == []
    assert _issues_for_rule_refs([], set(), "metabolic") == []
