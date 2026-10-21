"""G7：风险计算 / 查询 / 医生复核 API（同步执行，走真实迁移库）。"""
import sqlalchemy as sa

from app.db.base import SessionLocal
from app.models.audit_log import AuditLog
from app.models.knowledge_chunk import KnowledgeChunk
from app.models.risk_rule_execution import RiskRuleExecution
from tests.conftest import auth_header
from tests.test_state_api import _make_calculable, _setup_case

WHITELIST = {"DLP", "HUA", "GLU"}


def _calc_state(client, token, case_id) -> None:
    resp = client.post(
        f"/api/v1/cases/{case_id}/state/calculate", headers=auth_header(token)
    )
    assert resp.status_code == 200, resp.text


def _calc_risk(client, token, case_id) -> dict:
    resp = client.post(
        f"/api/v1/cases/{case_id}/risk/calculate", headers=auth_header(token)
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def _get_risk(client, token, case_id) -> dict:
    resp = client.get(
        f"/api/v1/cases/{case_id}/risk", headers=auth_header(token)
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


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


def _result(body: dict, code: str) -> dict:
    return next(r for r in body["results"] if r["definition_code"] == code)


def _ready_case(client, token, name="风险测试客户") -> int:
    _, case_id = _setup_case(client, token, name=name)
    _make_calculable(client, token, case_id)
    _calc_state(client, token, case_id)
    return case_id


# ---------------------------------------------------------------- 门禁与空态


def test_calculate_gate_requires_state_first(client, alice_token):
    _, case_id = _setup_case(client, alice_token, name="未算状态客户")
    _make_calculable(client, alice_token, case_id)
    resp = client.post(
        f"/api/v1/cases/{case_id}/risk/calculate", headers=auth_header(alice_token)
    )
    assert resp.status_code == 409, resp.text
    assert "系统总览" in resp.json()["message"]


def test_get_before_calculation_returns_explicit_empty(client, alice_token):
    _, case_id = _setup_case(client, alice_token, name="未算风险客户")
    _make_calculable(client, alice_token, case_id)
    body = _get_risk(client, alice_token, case_id)
    assert body["calculated"] is False
    assert body["latest_execution"] is None
    assert {d["code"] for d in body["definitions"]} == WHITELIST  # 恒定白名单
    assert body["results"] == []


# ---------------------------------------------------------------- 正常路径


def test_calculate_full_flow_with_trace_and_citations(client, alice_token):
    case_id = _ready_case(client, alice_token)
    body = _calc_risk(client, alice_token, case_id)

    # 演示标注 + 版本 + 摘要（TC 5.2 升高 / UA 480 升高 / FPG 5.4 未达演示阈值）
    assert body["execution"]["is_demo"] is True
    assert body["execution"]["rule_set_version"] == "demo-risk-1"
    assert body["summary"] == {
        "assessed": 3,
        "rejected": 0,
        "by_status": {"assessed": 3},
        "by_level": {"elevated": 2, "no_elevation": 1},
    }

    # 白名单恒定 3 类：类别数、结果数均不得超出
    assert {r["definition_code"] for r in body["results"]} == WHITELIST
    assert len(body["results"]) == 3

    dlp = _result(body, "DLP")
    assert dlp["status"] == "assessed" and dlp["level"] == "elevated"
    # Mock 样本：TC 5.2 升高 + LDLC 3.36 未达演示阈值 → 聚合为类别级升高
    assert dlp["hit_rule_codes"] == ["DLP-TC-ELEV", "DLP-LDL-NORM"]
    assert dlp["reject_reason"] is None
    # 说明 = 确定性模板：含类别名/规则码/标准化值，不含演示阈值
    assert "血脂异常" in dlp["explanation"]
    assert "DLP-TC-ELEV" in dlp["explanation"]
    assert "5.2" in dlp["explanation"]
    assert "5.18" not in dlp["explanation"]
    # 追溯：输入含来源行/任务
    tc = next(i for i in dlp["inputs"] if i["code"] == "TC")
    assert tc["value"] == 5.2 and tc["source"]["task_id"] > 0
    hit = next(m for m in dlp["matched"] if m["code"] == "DLP-TC-ELEV")
    assert hit["condition_text"] == "TC >= 5.18 mmol/L"
    assert hit["version"] == "demo-risk-1"
    # 引用快照：≥1 条且全字段（标题/原文/证据等级/演示标注）
    assert len(dlp["citations"]) >= 1
    cite = dlp["citations"][0]
    assert cite["title"] and cite["quote"]
    assert cite["evidence_level"].startswith("demo")
    assert cite["is_demo"] is True

    hua = _result(body, "HUA")
    assert hua["status"] == "assessed" and hua["level"] == "elevated"
    assert hua["hit_rule_codes"] == ["HUA-UA-ELEV"]
    assert len(hua["citations"]) >= 1

    glu = _result(body, "GLU")
    assert glu["status"] == "assessed" and glu["level"] == "no_elevation"
    assert glu["hit_rule_codes"] == ["GLU-FPG-NORM"]

    # 医生结论初始为空，与算法结论字段分存
    assert all(r["doctor_final_status"] is None for r in body["results"])
    assert _audit_exists("risk_calculated", case_id)


def test_get_after_calculate_matches_and_persists(client, alice_token):
    case_id = _ready_case(client, alice_token, name="查询客户")
    calc = _calc_risk(client, alice_token, case_id)
    got = _get_risk(client, alice_token, case_id)
    assert got["calculated"] is True
    assert got["latest_execution"]["id"] == calc["execution"]["id"]
    assert got["is_demo"] is True
    assert len(got["definitions"]) == 3
    assert _result(got, "DLP")["level"] == "elevated"
    assert len(_result(got, "DLP")["citations"]) == len(
        _result(calc, "DLP")["citations"]
    )


# ---------------------------------------------------------------- 重算与医生复核


def test_recalculate_keeps_history_and_preserves_doctor_final(
    client, alice_token
):
    case_id = _ready_case(client, alice_token, name="重算风险客户")
    first = _calc_risk(client, alice_token, case_id)

    resp = client.put(
        f"/api/v1/cases/{case_id}/risk/DLP/doctor-review",
        json={"status": "assessed", "level": "no_elevation",
              "reason": "结合既往复查结果复核（演示流程）"},
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 200, resp.text

    second = _calc_risk(client, alice_token, case_id)
    assert second["execution"]["id"] != first["execution"]["id"]

    with SessionLocal() as db:
        executions = db.scalars(
            sa.select(RiskRuleExecution).where(
                RiskRuleExecution.case_id == case_id
            )
        ).all()
    assert len(executions) == 2  # 历史 execution 全保留

    dlp = _result(second, "DLP")
    # 重算仅覆盖 algorithm 侧；医生结论字段原样保留
    assert dlp["level"] == "elevated"
    assert dlp["doctor_final_status"] == "assessed"
    assert dlp["doctor_final_level"] == "no_elevation"
    assert dlp["doctor_final_reason"] == "结合既往复查结果复核（演示流程）"
    assert dlp["doctor_final_by"] is not None
    assert dlp["doctor_final_at"] is not None


def test_doctor_review_keeps_algorithm_result(client, alice_token, alice_id):
    case_id = _ready_case(client, alice_token, name="医生复核客户")
    _calc_risk(client, alice_token, case_id)

    resp = client.put(
        f"/api/v1/cases/{case_id}/risk/DLP/doctor-review",
        json={"status": "assessed", "level": "no_elevation",
              "reason": "演示：医生复核后调整"},
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 200, resp.text
    row = resp.json()
    # 算法结果与医生最终结论并存，互不覆盖
    assert row["status"] == "assessed" and row["level"] == "elevated"
    assert row["doctor_final_status"] == "assessed"
    assert row["doctor_final_level"] == "no_elevation"
    assert row["doctor_final_by"] == alice_id
    assert row["doctor_final_at"] is not None
    assert _audit_exists("risk_doctor_reviewed", case_id)


def test_doctor_review_reject_status_without_level(client, alice_token):
    case_id = _ready_case(client, alice_token, name="存疑复核客户")
    _calc_risk(client, alice_token, case_id)
    resp = client.put(
        f"/api/v1/cases/{case_id}/risk/HUA/doctor-review",
        json={"status": "need_doctor_review",
              "reason": "需结合用药史再判断（演示流程）"},
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 200, resp.text
    row = resp.json()
    assert row["doctor_final_status"] == "need_doctor_review"
    assert row["doctor_final_level"] is None


def test_doctor_review_validation_errors(client, alice_token):
    case_id = _ready_case(client, alice_token, name="校验风险客户")
    _calc_risk(client, alice_token, case_id)
    url = f"/api/v1/cases/{case_id}/risk"

    # 白名单外类别 → 422（永不出现第四类）
    resp = client.put(
        f"{url}/CANCER/doctor-review",
        json={"status": "assessed", "level": "elevated", "reason": "x"},
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 422
    # 非法 status → 422
    resp = client.put(
        f"{url}/DLP/doctor-review",
        json={"status": "critical", "reason": "x"},
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 422
    # assessed 必须给 level → 422
    resp = client.put(
        f"{url}/DLP/doctor-review",
        json={"status": "assessed", "reason": "x"},
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 422
    # 拒答态不得带 level → 422
    resp = client.put(
        f"{url}/DLP/doctor-review",
        json={"status": "need_doctor_review", "level": "elevated",
              "reason": "x"},
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 422
    # 非法 level → 422
    resp = client.put(
        f"{url}/DLP/doctor-review",
        json={"status": "assessed", "level": "high", "reason": "x"},
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 422
    # 缺 reason → 422
    resp = client.put(
        f"{url}/DLP/doctor-review",
        json={"status": "assessed", "level": "elevated"},
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 422

    # 未计算过 → 409（先有算法结果才谈医生复核）
    _, case2 = _setup_case(client, alice_token, name="未算风险案例2")
    _make_calculable(client, alice_token, case2)
    _calc_state(client, alice_token, case2)
    resp = client.put(
        f"/api/v1/cases/{case2}/risk/DLP/doctor-review",
        json={"status": "assessed", "level": "elevated", "reason": "x"},
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 409


# ---------------------------------------------------------------- 引用快照不可变


def test_citation_snapshot_survives_knowledge_edit(client, alice_token):
    """引用为生成时快照：知识 chunk 后续替换不影响已生成引用。"""
    case_id = _ready_case(client, alice_token, name="快照客户")
    _calc_risk(client, alice_token, case_id)
    before = _result(_get_risk(client, alice_token, case_id), "DLP")["citations"]
    assert before

    with SessionLocal() as db:
        chunk_ids = [c["chunk_id"] for c in before]
        db.execute(
            sa.update(KnowledgeChunk)
            .where(KnowledgeChunk.id.in_(chunk_ids))
            .values(content="（知识已替换：新内容）")
        )
        db.commit()

    after = _result(_get_risk(client, alice_token, case_id), "DLP")["citations"]
    assert [c["quote"] for c in after] == [c["quote"] for c in before]


# ---------------------------------------------------------------- 权限与审计


def test_risk_endpoints_access_control(client, alice_token, bob_token):
    case_id = _ready_case(client, alice_token, name="越权风险客户")

    # 未登录 401
    assert (
        client.post(f"/api/v1/cases/{case_id}/risk/calculate").status_code == 401
    )
    assert client.get(f"/api/v1/cases/{case_id}/risk").status_code == 401
    assert (
        client.put(
            f"/api/v1/cases/{case_id}/risk/DLP/doctor-review",
            json={"status": "assessed", "level": "elevated", "reason": "x"},
        ).status_code
        == 401
    )

    # 他人案例一律 404
    assert (
        client.post(
            f"/api/v1/cases/{case_id}/risk/calculate",
            headers=auth_header(bob_token),
        ).status_code
        == 404
    )
    assert (
        client.get(
            f"/api/v1/cases/{case_id}/risk", headers=auth_header(bob_token)
        ).status_code
        == 404
    )
    assert (
        client.put(
            f"/api/v1/cases/{case_id}/risk/DLP/doctor-review",
            json={"status": "assessed", "level": "elevated", "reason": "x"},
            headers=auth_header(bob_token),
        ).status_code
        == 404
    )

    # 不存在/他人案例路径校验
    assert (
        client.get(
            "/api/v1/cases/999999/risk", headers=auth_header(alice_token)
        ).status_code
        == 404
    )
