"""G8：干预计算 / 查询 / 医生复核 API（同步执行，走真实迁移库）。

演示口径（dev 库 case 3 同链路）：血管/代谢亚健康 + DLP/HUA 升高 +
GLU 未升高 → 临床 2 / 生活方式 4 / 营养 2 条推荐，物理修复/精准抗衰
恒空态（白名单未交付），复查建议 2 条（周期演示示意）。
"""
import sqlalchemy as sa

from app.db.base import SessionLocal
from app.models.audit_log import AuditLog
from app.models.intervention_rule_execution import InterventionRuleExecution
from app.models.system_state_result import SystemStateResult
from tests.conftest import auth_header
from tests.test_risk_api import _calc_risk, _calc_state
from tests.test_state_api import _make_calculable, _setup_case

CATEGORIES = {
    "clinical", "lifestyle", "nutrition",
    "physical_recovery", "precision_antiaging",
}
BANNED_WORDS = ("概率", "确诊", "治愈", "疗效保证", "一定", "必然")


def _ready_case(client, token, name="干预测试客户") -> int:
    _, case_id = _setup_case(client, token, name=name)
    _make_calculable(client, token, case_id)
    _calc_state(client, token, case_id)
    _calc_risk(client, token, case_id)
    return case_id


def _calc(client, token, case_id) -> dict:
    resp = client.post(
        f"/api/v1/cases/{case_id}/interventions/calculate",
        headers=auth_header(token),
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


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


def test_calculate_gate_requires_state_then_risk(client, alice_token):
    # 未算 State → 409 引导「系统总览」
    _, case_id = _setup_case(client, alice_token, name="未算状态干预客户")
    _make_calculable(client, alice_token, case_id)
    resp = client.post(
        f"/api/v1/cases/{case_id}/interventions/calculate",
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 409, resp.text
    assert "系统总览" in resp.json()["message"]

    # 已算 State 未算 Risk → 409 引导「疾病风险」
    _calc_state(client, alice_token, case_id)
    resp = client.post(
        f"/api/v1/cases/{case_id}/interventions/calculate",
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 409, resp.text
    assert "疾病风险" in resp.json()["message"]


def test_get_before_calculation_returns_explicit_empty(client, alice_token):
    case_id = _ready_case(client, alice_token, name="未算干预客户")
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


def test_calculate_full_flow_case3(client, alice_token):
    case_id = _ready_case(client, alice_token)
    body = _calc(client, alice_token, case_id)

    assert body["execution"]["is_demo"] is True
    assert body["execution"]["rule_set_version"] == "demo-intervention-1"
    assert body["summary"]["recommended"] == 3
    assert body["summary"]["no_recommendation"] == 2
    assert body["summary"]["item_count"] == 8
    assert body["summary"]["review_count"] == 2

    # 恒定五类
    assert {c["category"] for c in body["categories"]} == CATEGORIES
    assert len(body["categories"]) == 5

    clinical = _category(body, "clinical")
    assert clinical["status"] == "recommended"
    assert len(clinical["items"]) == 2
    item = clinical["items"][0]
    assert item["definition_code"] == "CLIN-CARDIO"
    assert item["priority_label"] == "priority"  # 业务命名，非 P0/P1/P2
    assert item["require_review"] is True  # 临床全部需人工审核
    assert item["rule_code"] == "CLIN-CARDIO-R1"
    assert item["rule_version"] == "demo-intervention-1"
    # 理由=确定性模板：含条目/规则码/医生标注，不含禁词
    assert "CLIN-CARDIO-R1" in item["reason"]
    assert "医生" in item["reason"]
    for word in BANNED_WORDS:
        assert word not in item["reason"]

    lifestyle = _category(body, "lifestyle")
    assert lifestyle["status"] == "recommended"
    assert len(lifestyle["items"]) == 4

    nutrition = _category(body, "nutrition")
    assert nutrition["status"] == "recommended"
    assert len(nutrition["items"]) == 2
    assert nutrition["filtered"] == []  # 肝未评估：禁忌不触发

    # 物理修复/精准抗衰：恒空态（白名单未交付），空态文案固定
    for category in ("physical_recovery", "precision_antiaging"):
        ev = _category(body, category)
        assert ev["status"] == "no_recommendation"
        assert ev["empty_reason"] == "whitelist_not_delivered"
        assert ev["items"] == []
        assert "白名单" in ev["empty_reason_text"]

    # 复查建议 2 条：周期演示示意 + 关联引用
    reviews = body["review_recommendations"]
    assert len(reviews) == 2
    by_code = {r["code"]: r for r in reviews}
    assert by_code["RVW-DLP-LIPID"]["priority_label"] == "priority"
    assert "示意" in by_code["RVW-DLP-LIPID"]["period_demo"]
    assert by_code["RVW-DLP-LIPID"]["related_ref"] == "risk:DLP"
    assert all(r["is_demo"] for r in reviews)

    # 商品映射恒空
    assert body["product_services_count"] == 0
    assert body["product_mappings"] == []

    # execution 留痕：输入=State+Risk 结构化结论摘要
    with SessionLocal() as db:
        execution = db.scalar(
            sa.select(InterventionRuleExecution).where(
                InterventionRuleExecution.case_id == case_id
            )
        )
    assert execution is not None
    snapshot = execution.input_snapshot
    assert snapshot["state"]["vascular"] == "subhealth"
    assert snapshot["risk"]["DLP"] == {"status": "assessed", "level": "elevated"}
    trace_nutrition = execution.trace["nutrition"]
    assert trace_nutrition["status"] == "recommended"

    # 医生结论初始为空
    assert all(c["doctor_final_status"] is None for c in body["categories"])
    assert _audit_exists("intervention_calculated", case_id)


def test_get_after_calculate_persists_and_matches(client, alice_token):
    case_id = _ready_case(client, alice_token, name="干预查询客户")
    calc = _calc(client, alice_token, case_id)
    got = _get(client, alice_token, case_id)
    assert got["calculated"] is True
    assert got["latest_execution"]["id"] == calc["execution"]["id"]
    assert got["is_demo"] is True
    clinical = _category(got, "clinical")
    assert clinical["status"] == "recommended"
    assert len(clinical["items"]) == len(_category(calc, "clinical")["items"])
    assert len(got["review_recommendations"]) == 2


# ---------------------------------------------------------------- 禁忌过滤（测试项 10，API 层）


def test_contraindication_filter_e2e_via_state_result(client, alice_token):
    """肝系统被置为风险（DB 直改模拟）→ 护肝类营养条目命中条件但被禁忌过滤，
    条目不出现在结果、trace 留痕被滤原因与禁忌条件。"""
    case_id = _ready_case(client, alice_token, name="禁忌演示客户")
    with SessionLocal() as db:
        db.execute(
            sa.update(SystemStateResult)
            .where(
                SystemStateResult.case_id == case_id,
                SystemStateResult.system == "liver",
            )
            .values(algorithm_state="risk", unassessed_reason=None)
        )
        db.commit()

    body = _calc(client, alice_token, case_id)
    nutrition = _category(body, "nutrition")
    assert nutrition["status"] == "recommended"
    codes = [i["definition_code"] for i in nutrition["items"]]
    assert "NUT-LIVER" not in codes
    assert codes == ["NUT-OMEGA"]
    assert len(nutrition["filtered"]) == 1
    filtered = nutrition["filtered"][0]
    assert filtered["rule_code"] == "NUT-LIVER-R1"
    assert filtered["reason"] == "contraindication"
    assert filtered["contraindication"]["system"] == "liver"


def test_no_match_case_yields_no_recommendation(client, alice_token):
    """构造无命中（风险全部拒答 + 系统全部未评估）→ 三类 no_recommendation
    （无依据不编造），物理修复/精准抗衰仍为白名单空态。"""
    case_id = _ready_case(client, alice_token, name="无命中干预客户")
    with SessionLocal() as db:
        db.execute(
            sa.update(SystemStateResult)
            .where(SystemStateResult.case_id == case_id)
            .values(algorithm_state=None, unassessed_reason="no_input")
        )
        from app.models.risk_result import RiskResult

        db.execute(
            sa.update(RiskResult)
            .where(RiskResult.case_id == case_id)
            .values(status="unable_to_determine", level=None,
                    reject_reason="no_rule")
        )
        db.commit()

    body = _calc(client, alice_token, case_id)
    for category in ("clinical", "lifestyle", "nutrition"):
        ev = _category(body, category)
        assert ev["status"] == "no_recommendation"
        assert ev["empty_reason"] == "no_match"
        assert ev["items"] == []
        assert "不强行推荐" in ev["empty_reason_text"]
    assert body["summary"]["recommended"] == 0
    assert body["review_recommendations"] == []  # 复查条件同样不命中


# ---------------------------------------------------------------- 重算与医生复核


def test_recalculate_keeps_history_and_preserves_doctor_final(client, alice_token):
    case_id = _ready_case(client, alice_token, name="干预重算客户")
    first = _calc(client, alice_token, case_id)

    resp = client.put(
        f"/api/v1/cases/{case_id}/interventions/clinical/doctor-review",
        json={"status": "adopted", "reason": "同意算法推荐，纳入方案（演示）"},
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 200, resp.text

    second = _calc(client, alice_token, case_id)
    assert second["execution"]["id"] != first["execution"]["id"]

    with SessionLocal() as db:
        executions = db.scalars(
            sa.select(InterventionRuleExecution).where(
                InterventionRuleExecution.case_id == case_id
            )
        ).all()
    assert len(executions) == 2  # 历史 execution 全保留

    clinical = _category(second, "clinical")
    assert clinical["status"] == "recommended"  # 算法侧原值
    assert clinical["doctor_final_status"] == "adopted"
    assert clinical["doctor_final_reason"] == "同意算法推荐，纳入方案（演示）"
    assert clinical["doctor_final_by"] is not None
    assert clinical["doctor_final_at"] is not None


def test_doctor_review_statuses_and_validation(client, alice_token):
    case_id = _ready_case(client, alice_token, name="干预复核客户")
    _calc(client, alice_token, case_id)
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

    # 未计算过 → 409（先计算后复核）
    _, case2 = _setup_case(client, alice_token, name="未算干预复核客户")
    _make_calculable(client, alice_token, case2)
    _calc_state(client, alice_token, case2)
    _calc_risk(client, alice_token, case2)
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
