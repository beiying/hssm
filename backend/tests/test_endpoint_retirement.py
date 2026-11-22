"""端点退役（AI-triple-engine）：旧三步计算 + G6 旧 start 入口 410；GET 全部不变。

引擎代码保留（admin 试算依赖）；410 明示「已由一次 AI 分析取代」，
不静默 404（客户端可感知升级路径）。
"""
import sqlalchemy as sa

from app.db.base import SessionLocal
from app.models.state_rule_execution import StateRuleExecution
from tests.conftest import auth_header
from tests.test_state_api import _make_calculable, _setup_case

RETIRED = [
    ("/state/calculate", "POST"),
    ("/risk/calculate", "POST"),
    ("/interventions/calculate", "POST"),
    ("/ai-analysis/start", "POST"),
]


def test_retired_endpoints_return_410(client, alice_token):
    _, case_id = _setup_case(client, alice_token, name="退役端点客户")
    _make_calculable(client, alice_token, case_id)
    for path, method in RETIRED:
        resp = client.request(
            method, f"/api/v1/cases/{case_id}{path}", headers=auth_header(alice_token)
        )
        assert resp.status_code == 410, f"{path} 应 410，实际 {resp.status_code}"
        body = resp.json()
        assert body["code"] == "gone"
        assert "AI 分析" in body["message"]


def test_get_endpoints_unchanged_200(client, alice_token):
    """三张结论表与解释的全部 GET 零改动（前端取数链路原样工作）。"""
    _, case_id = _setup_case(client, alice_token, name="GET客户")
    for path in ("/state", "/risk", "/interventions", "/ai-analysis"):
        resp = client.get(
            f"/api/v1/cases/{case_id}{path}", headers=auth_header(alice_token)
        )
        assert resp.status_code == 200, f"{path} GET 应 200"
        body = resp.json()
        # 空态结构原样（calculated/analyzed 显式 False，不抛错不变形）
        flag = body.get("calculated", body.get("analyzed"))
        assert flag is False
