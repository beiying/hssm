"""G7：风险说明模板测试（确定性文案 / 禁词 / 无阈值 / 演示与医生标注）。"""
import pytest

from app.rules.risk_engine import (
    LEVEL_ELEVATED,
    LEVEL_NO_ELEVATION,
    STATUS_ASSESSED,
    STATUS_EVIDENCE_INSUFFICIENT,
    STATUS_NEED_DOCTOR_REVIEW,
    STATUS_NEED_FURTHER_EXAMINATION,
    STATUS_UNABLE_TO_DETERMINE,
    RiskDefinition,
    RiskEvaluation,
)
from app.rules import risk_templates

DEF = RiskDefinition(
    code="DLP", name="血脂异常", system="vascular",
    description="演示类别", version="demo-risk-1",
)

# PRD 10 硬边界：不输出概率 / 确诊 / 时间窗 / 确定性断言（测试锁定禁词）
BANNED_WORDS = ("概率", "确诊", "未来1-3年", "未来 1-3 年", "一定", "必然")

# 演示夹具阈值不得进入说明文案（阈值仅存在于追溯链 condition_text 中）
DEMO_THRESHOLDS = ("5.18", "3.37", "420", "7.0", "6.1", "6.0", "5.7")


def _assessed_evaluation(level: str = LEVEL_ELEVATED) -> RiskEvaluation:
    return RiskEvaluation(
        definition_code="DLP",
        status=STATUS_ASSESSED,
        level=level,
        reject_reason=None,
        inputs=[
            {
                "code": "TC", "standard_name": "总胆固醇",
                "value": 5.2, "unit": "mmol/L", "source": {"task_id": 1},
            }
        ],
        matched=[
            {"code": "DLP-TC-ELEV", "name": "总胆固醇达演示升高标准",
             "condition_text": "TC >= 5.18 mmol/L", "value": 5.2, "unit": "mmol/L"},
        ],
        suppressed=[],
        hit_rule_codes=["DLP-TC-ELEV"],
    )


def _reject_evaluation(status: str) -> RiskEvaluation:
    return RiskEvaluation(
        definition_code="DLP", status=status, level=None,
        reject_reason="no_input", inputs=[], matched=[], suppressed=[],
        hit_rule_codes=[],
    )


# ---------------------------------------------------------------- 确定性模板


def test_assessed_copy_contains_facts_not_thresholds():
    text = risk_templates.render_explanation(
        _assessed_evaluation(), DEF, ["血脂管理演示资料", "胆固醇与血管健康演示说明"]
    )
    assert "血脂异常" in text
    assert "升高" in text
    assert "DLP-TC-ELEV" in text  # 命中规则码（追溯锚点）
    assert "5.2" in text  # 标准化值是事实，可以出现
    assert "血脂管理演示资料" in text  # 引用标题
    for threshold in DEMO_THRESHOLDS:
        assert threshold not in text, threshold  # 演示阈值不入文案


def test_reject_copies_fixed_and_distinct_per_state():
    texts = {
        status: risk_templates.render_explanation(
            _reject_evaluation(status), DEF, []
        )
        for status in (
            STATUS_EVIDENCE_INSUFFICIENT,
            STATUS_UNABLE_TO_DETERMINE,
            STATUS_NEED_FURTHER_EXAMINATION,
            STATUS_NEED_DOCTOR_REVIEW,
        )
    }
    assert len(set(texts.values())) == 4  # 四态各有固定文案，互不相同
    assert all(t.strip() for t in texts.values())
    evidence = texts[STATUS_EVIDENCE_INSUFFICIENT]
    assert "证据不足" in evidence and "暂无法判断" in evidence
    assert "需进一步检查" in texts[STATUS_NEED_FURTHER_EXAMINATION]
    assert "医生" in texts[STATUS_NEED_DOCTOR_REVIEW]


@pytest.mark.parametrize(
    "status,level",
    [
        (STATUS_ASSESSED, LEVEL_ELEVATED),
        (STATUS_ASSESSED, LEVEL_NO_ELEVATION),
        (STATUS_EVIDENCE_INSUFFICIENT, None),
        (STATUS_UNABLE_TO_DETERMINE, None),
        (STATUS_NEED_FURTHER_EXAMINATION, None),
        (STATUS_NEED_DOCTOR_REVIEW, None),
    ],
)
def test_banned_words_absent_in_all_states(status, level):
    ev = (
        _assessed_evaluation(level)
        if status == STATUS_ASSESSED
        else _reject_evaluation(status)
    )
    text = risk_templates.render_explanation(ev, DEF, ["演示资料A", "演示资料B"])
    for word in BANNED_WORDS:
        assert word not in text, word


@pytest.mark.parametrize(
    "status,level",
    [
        (STATUS_ASSESSED, LEVEL_ELEVATED),
        (STATUS_ASSESSED, LEVEL_NO_ELEVATION),
        (STATUS_EVIDENCE_INSUFFICIENT, None),
        (STATUS_UNABLE_TO_DETERMINE, None),
        (STATUS_NEED_FURTHER_EXAMINATION, None),
        (STATUS_NEED_DOCTOR_REVIEW, None),
    ],
)
def test_demo_and_doctor_disclaimer_always_present(status, level):
    ev = (
        _assessed_evaluation(level)
        if status == STATUS_ASSESSED
        else _reject_evaluation(status)
    )
    text = risk_templates.render_explanation(ev, DEF, ["演示资料A"])
    assert "演示" in text  # 演示标注
    assert "医生" in text  # 须医生结合临床判断


def test_no_elevation_copy_makes_no_risk_promise():
    """「未升高」不得暗示无风险承诺。"""
    text = risk_templates.render_explanation(
        _assessed_evaluation(LEVEL_NO_ELEVATION), DEF, ["演示资料A"]
    )
    assert "未升高" in text
    assert "无风险" not in text
    assert "不会" not in text


def test_assessed_without_citations_states_honestly():
    """检索无命中时如实说明，不伪造引用。"""
    text = risk_templates.render_explanation(_assessed_evaluation(), DEF, [])
    assert "无匹配" in text or "未命中" in text
