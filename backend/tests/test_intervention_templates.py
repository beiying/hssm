"""G8：干预理由与空态文案模板（确定性组装，禁词与剂量数字测试锁定）。"""
import re

import pytest

from app.rules.intervention_engine import (
    EMPTY_CONFLICT_FILTERED_ALL,
    EMPTY_CONTRAINDICATED_ALL,
    EMPTY_NO_MATCH,
    EMPTY_WHITELIST_NOT_DELIVERED,
)
from app.rules.intervention_templates import render_empty_reason, render_item_reason

BANNED_WORDS = ("概率", "确诊", "治愈", "疗效保证", "一定", "必然")
_DOSAGE_PATTERN = re.compile(r"\d+(\.\d+)?\s*(mg|μg|ug|g|克|粒|毫升|ml)")


def _sample_item(**overrides) -> dict:
    item = {
        "definition_code": "CLIN-CARDIO",
        "name": "心血管专科随访评估",
        "category": "clinical",
        "description": "演示条目（非医学依据）",
        "priority_label": "priority",
        "require_review": True,
        "rule_code": "CLIN-CARDIO-R1",
        "rule_name": "规则",
        "rule_version": "demo-intervention-1",
        "matched_condition": {
            "source": "risk", "code": "DLP",
            "match_status": "assessed", "match_level": "elevated",
        },
        "matched_condition_text": "风险 DLP 状态 = assessed 且等级 = elevated",
    }
    item.update(overrides)
    return item


def test_item_reason_contains_facts_and_demo_marks():
    text = render_item_reason(_sample_item())
    assert "心血管专科随访评估" in text
    assert "CLIN-CARDIO-R1" in text
    assert "优先" in text
    assert "演示" in text
    assert "医生" in text


def test_item_reason_no_banned_words_no_dosage_numbers():
    for category in ("clinical", "lifestyle", "nutrition"):
        text = render_item_reason(_sample_item(category=category))
        for word in BANNED_WORDS:
            assert word not in text, (category, word)
        assert _DOSAGE_PATTERN.search(text) is None
        assert "mg" not in text


def test_item_reason_deterministic_same_input_same_output():
    assert render_item_reason(_sample_item()) == render_item_reason(_sample_item())


def test_empty_reason_fixed_copy_per_cause():
    no_match = render_empty_reason("生活方式", EMPTY_NO_MATCH)
    contra = render_empty_reason("营养补充", EMPTY_CONTRAINDICATED_ALL)
    conflict = render_empty_reason("生活方式", EMPTY_CONFLICT_FILTERED_ALL)
    whitelist = render_empty_reason("物理修复", EMPTY_WHITELIST_NOT_DELIVERED)
    # 三原因文案固定且互不相同，各含关键说明
    assert "不强行推荐" in no_match
    assert "生活方式" in no_match
    assert "禁忌" in contra
    assert "冲突" in conflict
    assert "白名单" in whitelist and "物理修复" in whitelist
    assert len({no_match, contra, conflict, whitelist}) == 4
    for text in (no_match, contra, conflict, whitelist):
        for word in BANNED_WORDS:
            assert word not in text


def test_empty_reason_unknown_cause_raises():
    with pytest.raises(ValueError):
        render_empty_reason("临床干预", "unknown_reason")
