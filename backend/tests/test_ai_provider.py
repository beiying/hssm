"""G6：LLMProvider 抽象与本地演示实现（纯单测，无 HTTP/DB）。

演示 Provider 为确定性模板组装：同输入同输出、零外部调用；
输出 schema 白名单锁定——不设计任何结构化医学结论字段（State/风险等级/
疾病概率/禁忌判断归 G4/G7 规则引擎，LLM 只做检索后的解释与表达）。
"""
import pytest

from app.ai.local_demo import LocalDemoLLM
from app.ai.provider import DIMENSIONS, get_llm_provider

# 输出白名单：新增字段必须显式扩这个集合（防止结论字段悄悄混入）
_TOP_LEVEL_KEYS = {"explanations", "customer_draft"}
_EXPLANATION_KEYS = {"system", "dimension", "content", "evidence_status", "citations"}
_CITATION_KEYS = {
    "source_id", "document_id", "chunk_id", "title", "source_type",
    "version", "page", "section", "quote", "evidence_level",
    "kind",  # Knowledge-evidence-mode 卡 A：依据类型（文献 / 规则型三子类）
    "is_demo",
}


def _retrieval(system: str, n: int = 2) -> list[dict]:
    """G5 检索素材的最小仿真（字段与 KnowledgeSearchItem 一致）。"""
    return [
        {
            "chunk_id": i + 1,
            "document_id": i + 1,
            "title": f"演示文档{system}-{i}",
            "source_type": "guideline",
            "version": "demo-knowledge-1",
            "system": system,
            "section": f"第{i + 1}节",
            "page": i + 1,
            "content": f"{system} 相关演示合成文本 {i}，不构成医学依据。",
            "evidence_level": "demo-a",
            "is_demo": True,
            "score": 0.25,
        }
        for i in range(n)
    ]


def _context() -> dict:
    """最小案例上下文：血管已评估（subhealth）+ 其余未评估。"""
    return {
        "case_id": 3,
        "case_name": "演示案例",
        "systems": [
            {
                "system": "vascular",
                "system_name": "血管",
                "state": "subhealth",
                "state_label": "亚健康",
                "hit_rules": [{"code": "VASC-TC-ELEV", "name": "总胆固醇偏高（演示）"}],
                "indicators": [
                    {"code": "TC", "standard_name": "总胆固醇", "value": 5.2, "unit": "mmol/L"},
                ],
            },
            {
                "system": "nerve",
                "system_name": "神经",
                "state": None,
                "state_label": None,
                "hit_rules": [],
                "indicators": [],
            },
        ],
        "retrieval": {
            "vascular": _retrieval("vascular"),
            "nerve": _retrieval("nerve"),
        },
    }


# ---------------------------------------------------------------- Provider 元信息


def test_demo_provider_metadata():
    provider = LocalDemoLLM()
    assert provider.name == "local_demo"
    assert provider.model_version == "local-demo-1"
    assert provider.is_demo is True


def test_factory_resolves_local_demo():
    provider = get_llm_provider("local_demo")
    assert isinstance(provider, LocalDemoLLM)
    assert get_llm_provider() is not None  # 默认来自配置


def test_factory_rejects_unknown_provider():
    with pytest.raises(ValueError, match="未知"):
        get_llm_provider("gpt-999")


def test_dimensions_constant():
    assert DIMENSIONS == ("clinical", "functional", "longevity")


# ---------------------------------------------------------------- 输出 schema 白名单


def test_output_top_level_key_whitelist():
    out = LocalDemoLLM().generate(_context())
    assert set(out) == _TOP_LEVEL_KEYS  # 无 state/level/risk/probability/diagnosis


def test_explanation_and_citation_key_whitelists():
    out = LocalDemoLLM().generate(_context())
    assert len(out["explanations"]) > 0
    for exp in out["explanations"]:
        assert set(exp) == _EXPLANATION_KEYS
        for citation in exp["citations"]:
            assert set(citation) == _CITATION_KEYS


# ---------------------------------------------------------------- 生成行为


def test_assessed_system_gets_three_supported_dimensions_with_citations():
    out = LocalDemoLLM().generate(_context())
    vascular = [e for e in out["explanations"] if e["system"] == "vascular"]
    assert len(vascular) == 3
    assert {e["dimension"] for e in vascular} == set(DIMENSIONS)
    for exp in vascular:
        assert exp["evidence_status"] == "supported"
        assert len(exp["citations"]) >= 1
        # 引用快照字段齐全且取自检索素材（含 chunk 原文）
        first = exp["citations"][0]
        assert first["quote"]
        assert first["document_id"] > 0 and first["chunk_id"] > 0
        assert first["is_demo"] is True
        assert first["evidence_level"]


def test_nerve_always_insufficient_with_fixed_copy_and_zero_citations():
    """演示「证据不足」路径：即使知识库有命中也固定输出 insufficient。"""
    out = LocalDemoLLM().generate(_context())
    nerve = [e for e in out["explanations"] if e["system"] == "nerve"]
    assert len(nerve) == 3
    for exp in nerve:
        assert exp["evidence_status"] == "insufficient"
        assert exp["citations"] == []
        assert "证据不足" in exp["content"]


def test_unassessed_system_without_retrieval_is_insufficient():
    """未评估且无检索命中的系统：不伪造解释，输出证据不足。"""
    ctx = _context()
    ctx["systems"].append(
        {
            "system": "gut",
            "system_name": "肠道",
            "state": None,
            "state_label": None,
            "hit_rules": [],
            "indicators": [],
        }
    )
    out = LocalDemoLLM().generate(ctx)
    gut = [e for e in out["explanations"] if e["system"] == "gut"]
    assert len(gut) == 3
    assert all(e["evidence_status"] == "insufficient" for e in gut)


def test_assessed_system_with_no_retrieval_hits_becomes_insufficient():
    """已评估但检索无命中：证据不足，不硬凑引用。"""
    ctx = _context()
    ctx["retrieval"]["vascular"] = []
    out = LocalDemoLLM().generate(ctx)
    vascular = [e for e in out["explanations"] if e["system"] == "vascular"]
    assert all(e["evidence_status"] == "insufficient" for e in vascular)
    assert all(e["citations"] == [] for e in vascular)


def test_content_contains_no_rule_threshold_or_probability_claims():
    """演示文案不得出现规则阈值（如 5.18）或概率/诊断类断言词。"""
    out = LocalDemoLLM().generate(_context())
    banned = ("5.18", "概率", "确诊", "诊断出", "一定", "必然")
    for exp in out["explanations"]:
        for token in banned:
            assert token not in exp["content"], (token, exp["content"])
        assert "演示" in exp["content"] or "医生" in exp["content"]


def test_customer_draft_is_templated_and_doctor_only():
    out = LocalDemoLLM().generate(_context())
    draft = out["customer_draft"]
    assert isinstance(draft, str) and len(draft) > 20
    assert "医生审核" in draft


def test_deterministic_output_for_same_input():
    provider = LocalDemoLLM()
    assert provider.generate(_context()) == provider.generate(_context())
