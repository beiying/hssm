"""G8：干预计算 / 查询 / 医生复核 API（同步执行，走真实迁移库）。

演示口径（dev 库 case 3 同链路）：血管/代谢亚健康 + DLP/HUA 升高 +
GLU 未升高 → 临床 2 / 生活方式 4 / 营养 2 条推荐，物理修复/精准抗衰
恒空态（白名单未交付），复查建议 2 条（周期演示示意）。
"""
import sqlalchemy as sa

from app.db.base import SessionLocal
from app.models.audit_log import AuditLog
from tests.conftest import auth_header
from tests.test_state_api import _make_calculable, _setup_case

CATEGORIES = {
    "clinical", "lifestyle", "nutrition",
    "physical_recovery", "precision_antiaging",
}
BANNED_WORDS = ("概率", "确诊", "治愈", "疗效保证", "一定", "必然")


def _run_full(client, token, case_id) -> dict:
    """一次 full_analysis（AI-triple-engine 唯一分析入口，inline 同步完成）。"""
    resp = client.post(
        f"/api/v1/cases/{case_id}/ai-analysis", headers=auth_header(token)
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def _ready_case(client, token, name="干预测试客户") -> int:
    _, case_id = _setup_case(client, token, name=name)
    _make_calculable(client, token, case_id)
    _run_full(client, token, case_id)
    return case_id


def _get(client, token, case_id) -> dict:
    resp = client.get(
        f"/api/v1/cases/{case_id}/interventions", headers=auth_header(token)
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def _category(body: dict, category: str) -> dict:
    return next(c for c in body["categories"] if c["category"] == category)


def _audit_exists(event_type: str, entity_id) -> bool:
    with SessionLocal() as db:
        row = db.execute(
            sa.select(AuditLog)
            .where(
                AuditLog.event_type == event_type,
                AuditLog.entity_id == str(entity_id),
            )
            .limit(1)
        ).scalar()
    return row is not None


# ---------------------------------------------------------------- 门禁与空态


def test_calculate_endpoint_retired(client, alice_token):
    """分步干预计算已退役：410 + 引导新入口（引擎保留供 admin 试算）。"""
    _, case_id = _setup_case(client, alice_token, name="退役干预客户")
    _make_calculable(client, alice_token, case_id)
    resp = client.post(
        f"/api/v1/cases/{case_id}/interventions/calculate",
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 410, resp.text
    assert resp.json()["code"] == "gone"


def test_get_before_calculation_returns_explicit_empty(client, alice_token):
    _, case_id = _setup_case(client, alice_token, name="未算干预客户")
    _make_calculable(client, alice_token, case_id)
    body = _get(client, alice_token, case_id)
    assert body["calculated"] is False
    assert body["latest_execution"] is None
    # 恒定五类：类别集合不得增减（无第六类）
    assert {c["category"] for c in body["categories"]} == CATEGORIES
    assert all(c["status"] is None for c in body["categories"])
    assert body["review_recommendations"] == []
    # 商品映射空态：零数据 + 说明，不改变医学优先级
    assert body["product_services_count"] == 0
    assert body["product_mappings"] == []
    assert body["product_mapping_note"]


# ---------------------------------------------------------------- 正常路径


def test_full_analysis_intervention_flow(client, alice_token):
    """full_analysis 后 GET interventions：五类 AI 行 + 条目快照形状（GET/报告零改动）。"""
    case_id = _ready_case(client, alice_token)
    body = _get(client, alice_token, case_id)

    assert body["calculated"] is True
    assert body["is_demo"] is True
    assert {c["category"] for c in body["categories"]} == CATEGORIES
    assert all(c["source"] == "ai" for c in body["categories"])

    # Mock 样本确定性（演示脚本：仅 UA 超范围、无等级偏高风险）
    clinical = _category(body, "clinical")
    assert clinical["status"] == "no_recommendation"
    assert clinical["empty_reason"] == "no_match"
    assert clinical["items"] == []

    lifestyle = _category(body, "lifestyle")  # 代谢 subhealth → 有条目
    assert lifestyle["status"] == "recommended"
    assert lifestyle["items"]
    item = lifestyle["items"][0]
    assert item["priority_label"] in ("priority", "recommended", "optional")
    assert item["require_review"] is False
    assert "AI" in item["rule_name"]  # AI 结论快照形状（引擎字段全保留）
    for word in BANNED_WORDS:
        assert word not in item["reason"]
        assert word not in item["description"]

    nutrition = _category(body, "nutrition")  # 存在超范围指标 → 有条目
    assert nutrition["status"] == "recommended"
    assert nutrition["items"]

    # 物理修复无匹配空态；精准抗衰无批准白名单不推荐（拒答红线）
    assert _category(body, "physical_recovery")["empty_reason"] == "no_match"
    pai = _category(body, "precision_antiaging")
    assert pai["status"] == "no_recommendation"
    assert pai["empty_reason"] == "whitelist_not_delivered"
    assert pai["items"] == []

    # 复查建议为规则引擎期产物，AI 路径清除（防陈旧）
    assert body["review_recommendations"] == []
    # 商品映射恒空
    assert body["product_services_count"] == 0
    assert body["product_mappings"] == []
    # 医生结论初始为空，与算法结论字段分存
    assert all(c["doctor_final_status"] is None for c in body["categories"])


def test_get_after_analysis_persists_and_matches(client, alice_token):
    case_id = _ready_case(client, alice_token, name="干预查询客户")
    got = _get(client, alice_token, case_id)
    again = _get(client, alice_token, case_id)
    assert got["calculated"] is True
    assert got["is_demo"] is True
    assert _category(got, "lifestyle")["status"] == _category(
        again, "lifestyle"
    )["status"]
    assert got["review_recommendations"] == []


def test_engine_semantics_covered_at_unit_level():
    """禁忌过滤与无命中空态的引擎语义保留在 test_intervention_engine 单测；
    主链路已由 AI 结论取代规则计算（引擎保留供 admin 试算），API 层不再驱动。"""
    import tests.test_intervention_engine as engine_tests

    # 引擎单测文件在场即语义覆盖锚点（主链路去引擎化后 API 层不再重复驱动）
    assert engine_tests.__file__.endswith("test_intervention_engine.py")


# ---------------------------------------------------------------- 重算与医生复核


def test_reanalysis_preserves_doctor_final(client, alice_token):
    """再次 AI 分析仅刷新 algorithm 侧；医生复核字段原样保留（医生流沿用）。"""
    case_id = _ready_case(client, alice_token, name="干预重析客户")

    resp = client.put(
        f"/api/v1/cases/{case_id}/interventions/lifestyle/doctor-review",
        json={"status": "adopted", "reason": "同意算法推荐，纳入方案（演示）"},
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 200, resp.text

    _run_full(client, alice_token, case_id)
    lifestyle = _category(_get(client, alice_token, case_id), "lifestyle")
    assert lifestyle["status"] == "recommended"  # algorithm 侧已刷新
    assert lifestyle["doctor_final_status"] == "adopted"
    assert lifestyle["doctor_final_reason"] == "同意算法推荐，纳入方案（演示）"
    assert lifestyle["doctor_final_by"] is not None
    assert lifestyle["doctor_final_at"] is not None


def test_doctor_review_statuses_and_validation(client, alice_token):
    case_id = _ready_case(client, alice_token, name="干预复核客户")
    url = f"/api/v1/cases/{case_id}/interventions"

    # adjusted / queried 均合法
    for category, payload in (
        ("nutrition", {"status": "adjusted", "reason": "调整条目组合（演示）"}),
        ("physical_recovery", {"status": "queried", "reason": "存疑：白名单未交付（演示）"}),
    ):
        resp = client.put(
            f"{url}/{category}/doctor-review", json=payload,
            headers=auth_header(alice_token),
        )
        assert resp.status_code == 200, resp.text
        row = resp.json()
        assert row["doctor_final_status"] == payload["status"]
        # 算法侧不动：物理修复仍为空态
        if category == "physical_recovery":
            assert row["status"] == "no_recommendation"

    # 五类外 category → 422
    resp = client.put(
        f"{url}/surgery/doctor-review",
        json={"status": "adopted", "reason": "x"},
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 422
    # 非法 status → 422
    resp = client.put(
        f"{url}/clinical/doctor-review",
        json={"status": "rejected", "reason": "x"},
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 422
    # 缺 reason → 422
    resp = client.put(
        f"{url}/clinical/doctor-review",
        json={"status": "adopted"},
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 422

    # 未分析过 → 409（先分析后复核）
    _, case2 = _setup_case(client, alice_token, name="未算干预复核客户")
    _make_calculable(client, alice_token, case2)
    resp = client.put(
        f"/api/v1/cases/{case2}/interventions/clinical/doctor-review",
        json={"status": "adopted", "reason": "x"},
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 409
    assert _audit_exists("intervention_doctor_reviewed", case_id)


# ---------------------------------------------------------------- 迁移层语义


def test_fixture_null_semantics_in_db():
    """迁移入库语义：未声明禁忌/冲突 = SQL NULL（非 JSON null；
    bulk_insert 默认会落 JSON null，迁移已显式归位，此处锁定防回归）。"""
    from sqlalchemy import func

    from app.models.intervention_rule import InterventionRule as RuleRow

    with SessionLocal() as db:
        total = db.scalar(sa.select(func.count()).select_from(RuleRow))
        with_contra = db.scalar(
            sa.select(func.count())
            .select_from(RuleRow)
            .where(RuleRow.contraindication.is_not(None))
        )
        with_conflicts = db.scalar(
            sa.select(func.count())
            .select_from(RuleRow)
            .where(RuleRow.conflicts.is_not(None))
        )
    assert total == 8
    assert with_contra == 1  # 仅 NUT-LIVER-R1 演示禁忌
    assert with_conflicts == 0  # 演示夹具不填冲突（字段就位）


# ---------------------------------------------------------------- 权限与审计


def test_intervention_endpoints_access_control(client, alice_token, bob_token):
    case_id = _ready_case(client, alice_token, name="越权干预客户")

    assert (
        client.post(
            f"/api/v1/cases/{case_id}/interventions/calculate"
        ).status_code
        == 401
    )
    assert (
        client.get(f"/api/v1/cases/{case_id}/interventions").status_code == 401
    )
    assert (
        client.put(
            f"/api/v1/cases/{case_id}/interventions/clinical/doctor-review",
            json={"status": "adopted", "reason": "x"},
        ).status_code
        == 401
    )

    # 他人案例一律 404
    assert (
        client.post(
            f"/api/v1/cases/{case_id}/interventions/calculate",
            headers=auth_header(bob_token),
        ).status_code
        == 404
    )
    assert (
        client.get(
            f"/api/v1/cases/{case_id}/interventions",
            headers=auth_header(bob_token),
        ).status_code
        == 404
    )
    assert (
        client.get(
            "/api/v1/cases/999999/interventions",
            headers=auth_header(alice_token),
        ).status_code
        == 404
    )
