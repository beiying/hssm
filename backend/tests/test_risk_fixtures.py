"""G7：风险演示夹具完整性（白名单 3 类 / 全 is_demo / 指标在字典内）。"""
from app.rules.fixtures import indicator_dictionary as dict_fixtures
from app.rules.fixtures import risk_rules as fixtures

WHITELIST_CODES = {"DLP", "HUA", "GLU"}


def test_whitelist_exactly_three_confirmed_categories():
    """前置决定：演示白名单恒定 3 类（血脂异常/尿酸升高/糖代谢）。"""
    codes = {d["code"] for d in fixtures.DEFINITIONS}
    assert codes == WHITELIST_CODES
    by_code = {d["code"]: d for d in fixtures.DEFINITIONS}
    assert by_code["DLP"]["name"] == "血脂异常"
    assert by_code["DLP"]["system"] == "vascular"
    assert by_code["HUA"]["name"] == "尿酸升高"
    assert by_code["HUA"]["system"] == "metabolic"
    assert by_code["GLU"]["name"] == "糖代谢"
    assert by_code["GLU"]["system"] == "metabolic"


def test_definitions_all_demo_and_versioned():
    for d in fixtures.DEFINITIONS:
        assert d["version"] == fixtures.RULE_SET_VERSION
        assert "演示" in d["description"]  # 描述自带演示标注


def test_every_rule_references_whitelist_definition():
    for r in fixtures.ENTRIES:
        assert r["definition"] in WHITELIST_CODES


def test_rule_indicators_exist_in_indicator_dictionary():
    dict_codes = {e["code"] for e in dict_fixtures.ENTRIES}
    for r in fixtures.ENTRIES:
        assert r["indicator"] in dict_codes, r["indicator"]


def test_rule_actions_are_valid_engine_actions():
    valid = {
        "elevated", "no_elevation",
        "need_further_examination", "need_doctor_review",
    }
    for r in fixtures.ENTRIES:
        assert r["action"] in valid, r["code"]
        assert r["operator"] in (">", ">=", "<", "<=")


def test_indicator_groups_pair_elev_with_norm_or_reject():
    """同一指标互斥组内：最高优先级为 ELEV，最低为 NORM，中间允许临界拒答。"""
    groups: dict[str, list[dict]] = {}
    for r in fixtures.ENTRIES:
        groups.setdefault(r["exclusive_group"], []).append(r)
    for group, rules in groups.items():
        actions = [r["action"] for r in rules]
        assert "elevated" in actions and "no_elevation" in actions, group
        top = min(rules, key=lambda r: r["priority"])
        assert top["action"] == "elevated", group
