"""AI-triple-engine 共享铺数：指标确认 + 一次 full_analysis（inline 演示 runner）。

旧三步 calculate 端点退役后，集成测试的数据准备统一走新唯一分析入口
（conftest 钉 AI_PROVIDER=local_demo + AI_WORKER_MODE=inline：同步、离线、
可复现）；需要规则引擎 execution 语义的用例改直接调用 service 层
（引擎代码保留，见各用例）。
"""
from tests.conftest import auth_header
from tests.test_state_api import _make_calculable, _setup_case


def run_full_analysis(client, token, name="AI分析客户") -> int:
    """建案 → 指标确认 → 一次 full_analysis（同步完成），返回 case_id。"""
    _, case_id = _setup_case(client, token, name=name)
    _make_calculable(client, token, case_id)
    resp = client.post(
        f"/api/v1/cases/{case_id}/ai-analysis", headers=auth_header(token)
    )
    assert resp.status_code == 200, resp.text
    return case_id
