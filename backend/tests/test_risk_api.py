"""G7：风险计算 / 查询 / 医生复核 API（同步执行，走真实迁移库）。"""
import sqlalchemy as sa

from app.db.base import SessionLocal
from app.models.audit_log import AuditLog
from app.models.knowledge_chunk import KnowledgeChunk
from tests.conftest import auth_header
from tests.test_state_api import _make_calculable, _setup_case

WHITELIST = {"DLP", "HUA", "GLU"}


def _run_full(client, token, case_id) -> dict:
    """一次 full_analysis（AI-triple-engine 唯一分析入口，inline 同步完成）。"""
    resp = client.post(
        f"/api/v1/cases/{case_id}/ai-analysis", headers=auth_header(token)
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
    _run_full(client, token, case_id)
    return case_id


# ---------------------------------------------------------------- 门禁与空态


def test_calculate_endpoint_retired(client, alice_token):
    """分步风险计算已退役：410 + 引导新入口（引擎保留供 admin 试算）。"""
    _, case_id = _setup_case(client, alice_token, name="退役风险客户")
    _make_calculable(client, alice_token, case_id)
    resp = client.post(
        f"/api/v1/cases/{case_id}/risk/calculate", headers=auth_header(alice_token)
    )
    assert resp.status_code == 410, resp.text
    assert resp.json()["code"] == "gone"


def test_get_before_calculation_returns_explicit_empty(client, alice_token):
    _, case_id = _setup_case(client, alice_token, name="未算风险客户")
    _make_calculable(client, alice_token, case_id)
    body = _get_risk(client, alice_token, case_id)
    assert body["calculated"] is False
    assert body["latest_execution"] is None
    assert {d["code"] for d in body["definitions"]} == WHITELIST  # 恒定白名单
    assert body["results"] == []


# ---------------------------------------------------------------- 正常路径


def test_full_analysis_risk_flow(client, alice_token):
    """full_analysis 后 GET risk：白名单逐类 AI 行、四级等级、无引用（规则码引用）。"""
    case_id = _ready_case(client, alice_token)
    body = _get_risk(client, alice_token, case_id)

    assert body["calculated"] is True
    assert body["is_demo"] is True
    assert {r["definition_code"] for r in body["results"]} == WHITELIST
    assert len(body["results"]) == 3

    # Mock 样本确定性（演示脚本：仅 UA 480 超范围 → 每类低等级；HUA 引用 UA 相关规则）
    for code in WHITELIST:
        row = _result(body, code)
        assert row["status"] == "assessed", code
        assert row["level"] == "low", code
        assert row["source"] == "ai"
        assert row["reject_reason"] is None
        assert row["explanation"]
        assert row["doctor_final_status"] is None
    hua = _result(body, "HUA")
    assert hua["hit_rule_codes"]  # UA 超范围 → 引用 HUA 相关规则码（闭集内）
    assert _result(body, "DLP")["hit_rule_codes"] == []  # TC/LDLC 在范围内
    # AI 风险行不携带知识引用（引用归 Knowledge 段解释）
    assert all(r["citations"] == [] for r in body["results"])


def test_get_after_analysis_matches_and_persists(client, alice_token):
    case_id = _ready_case(client, alice_token, name="查询客户")
    got = _get_risk(client, alice_token, case_id)
    again = _get_risk(client, alice_token, case_id)
    assert got["calculated"] is True
    assert got["is_demo"] is True
    assert len(got["definitions"]) == 3
    assert _result(got, "DLP")["level"] == "low"
    assert _result(got, "DLP")["level"] == _result(again, "DLP")["level"]


# ---------------------------------------------------------------- 重算与医生复核


def test_reanalysis_preserves_doctor_final(client, alice_token):
    """再次 AI 分析仅刷新 algorithm 侧；医生复核字段原样保留（医生流沿用）。"""
    case_id = _ready_case(client, alice_token, name="重析风险客户")

    resp = client.put(
        f"/api/v1/cases/{case_id}/risk/DLP/doctor-review",
        json={"status": "assessed", "level": "no_elevation",
              "reason": "结合既往复查结果复核（演示流程）"},
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 200, resp.text

    _run_full(client, alice_token, case_id)
    dlp = _result(_get_risk(client, alice_token, case_id), "DLP")
    assert dlp["level"] == "low"  # algorithm 侧已刷新
    assert dlp["doctor_final_status"] == "assessed"
    assert dlp["doctor_final_level"] == "no_elevation"
    assert dlp["doctor_final_reason"] == "结合既往复查结果复核（演示流程）"
    assert dlp["doctor_final_by"] is not None
    assert dlp["doctor_final_at"] is not None


def test_doctor_review_keeps_algorithm_result(client, alice_token, alice_id):
    case_id = _ready_case(client, alice_token, name="医生复核客户")

    resp = client.put(
        f"/api/v1/cases/{case_id}/risk/DLP/doctor-review",
        json={"status": "assessed", "level": "no_elevation",
              "reason": "演示：医生复核后调整"},
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 200, resp.text
    row = resp.json()
    # 算法结果与医生最终结论并存，互不覆盖
    assert row["status"] == "assessed" and row["level"] == "low"
    assert row["doctor_final_status"] == "assessed"
    assert row["doctor_final_level"] == "no_elevation"
    assert row["doctor_final_by"] == alice_id
    assert row["doctor_final_at"] is not None
    assert _audit_exists("risk_doctor_reviewed", case_id)


def test_doctor_review_reject_status_without_level(client, alice_token):
    case_id = _ready_case(client, alice_token, name="存疑复核客户")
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
    url = f"/api/v1/cases/{case_id}/risk"

    # 白名单外类别 → 422（永不出现第四类）
    resp = client.put(
        f"{url}/CANCER/doctor-review",
        json={"status": "assessed", "level": "high", "reason": "x"},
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
        json={"status": "need_doctor_review", "level": "high",
              "reason": "x"},
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 422
    # 非法 level → 422（旧值 elevated 已退役，四级外仍拒）
    resp = client.put(
        f"{url}/DLP/doctor-review",
        json={"status": "assessed", "level": "severe", "reason": "x"},
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 422
    resp = client.put(
        f"{url}/DLP/doctor-review",
        json={"status": "assessed", "level": "elevated", "reason": "x"},
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 422
    # 缺 reason → 422
    resp = client.put(
        f"{url}/DLP/doctor-review",
        json={"status": "assessed", "level": "high"},
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 422

    # 未计算过 → 409（先有算法结果才谈医生复核）
    _, case2 = _setup_case(client, alice_token, name="未算风险案例2")
    resp = client.put(
        f"/api/v1/cases/{case2}/risk/DLP/doctor-review",
        json={"status": "assessed", "level": "high", "reason": "x"},
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 409


# ---------------------------------------------------------------- 引用快照不可变


def test_citation_snapshot_survives_knowledge_edit(client, alice_token):
    """引用为生成时快照：知识 chunk 后续替换不影响已生成引用（Knowledge 段）。"""
    case_id = _ready_case(client, alice_token, name="快照客户")
    ai = client.get(
        f"/api/v1/cases/{case_id}/ai-analysis", headers=auth_header(alice_token)
    ).json()
    supported = [
        e for e in ai["current_version"]["explanations"]
        if e["evidence_status"] == "supported" and e["citations"]
    ]
    assert supported, "演示知识库应命中至少一个系统-维度"
    before = supported[0]["citations"]

    with SessionLocal() as db:
        db.execute(
            sa.update(KnowledgeChunk)
            .where(KnowledgeChunk.id.in_([c["chunk_id"] for c in before]))
            .values(content="（知识已替换：新内容）")
        )
        db.commit()

    ai_after = client.get(
        f"/api/v1/cases/{case_id}/ai-analysis", headers=auth_header(alice_token)
    ).json()
    after = next(
        e for e in ai_after["current_version"]["explanations"]
        if e["id"] == supported[0]["id"]
    )["citations"]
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
            json={"status": "assessed", "level": "high", "reason": "x"},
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
            json={"status": "assessed", "level": "high", "reason": "x"},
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
