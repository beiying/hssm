"""G4：演示规则夹具结构校验（阈值数字纯属演示驱动数据，非医学依据）。"""
from app.rules.engine import STATE_LEVELS, SYSTEMS
from app.rules.fixtures import indicator_dictionary as dict_fixture
from app.rules.fixtures import state_rules as state_fixture

_DICT_CODES = {e["code"] for e in dict_fixture.ENTRIES}


def test_fixture_rule_count_in_agreed_range():
    # 前置条件②：八系统全覆盖约 15～20 条演示规则
    assert 15 <= len(state_fixture.ENTRIES) <= 20


def test_fixture_rules_reference_only_dictionary_indicators():
    # 夹具规则只允许引用 G3 字典夹具中存在的指标（不得发明指标）
    for e in state_fixture.ENTRIES:
        assert e["indicator"] in _DICT_CODES, e["code"]


def test_fixture_rules_structurally_valid():
    codes = set()
    for e in state_fixture.ENTRIES:
        assert e["code"] not in codes, e["code"]  # 规则 code 唯一
        codes.add(e["code"])
        assert e["system"] in SYSTEMS
        assert e["indicator"] in _DICT_CODES
        assert e["operator"] in {">", ">=", "<", "<="}
        assert isinstance(e["threshold"], (int, float))
        assert e["action"] in STATE_LEVELS
        assert isinstance(e["priority"], int) and e["priority"] > 0
        group = e.get("exclusive_group")
        assert group is None or isinstance(group, str)


def test_fixture_covers_systems_with_unassessed_demo():
    """神经/肠道/骨骼肌肉故意无规则：端到端演示「未评估」空态。"""
    covered = {e["system"] for e in state_fixture.ENTRIES}
    assert {"liver", "vascular", "metabolic", "immune", "endocrine"} <= covered
    assert "gut" not in covered and "nerve" not in covered and "musculoskeletal" not in covered


def test_fixture_contains_exclusive_groups_and_priorities():
    groups = [e["exclusive_group"] for e in state_fixture.ENTRIES if e.get("exclusive_group")]
    assert groups, "夹具必须含互斥组演示"
    priorities = {e["priority"] for e in state_fixture.ENTRIES}
    assert len(priorities) >= 2, "夹具必须含优先级差异演示"


def test_fixture_version_and_source_marked_demo():
    assert state_fixture.RULE_SET_VERSION.startswith("demo-")
    assert "演示" in state_fixture.FIXTURE_SOURCE or "D04" in state_fixture.FIXTURE_SOURCE
