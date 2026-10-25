"""OCR 真实引擎 API 层：页数 422 上限 + 公共层 needs_review + 人工校验门禁保留。

验收对应：用例5（字段校验/多页同名）、用例6（门禁与回归、页数 >30 → 422）。
"""
import pytest

from tests.conftest import auth_header
from tests.test_customers import _create_customer
from tests import ocr_fixtures


@pytest.fixture
def rapidocr_mode(monkeypatch):
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "ocr_provider", "rapidocr")


def _setup_case(client, token, name="引擎测试客户") -> int:
    customer = _create_customer(client, token, name=name)
    resp = client.post(
        "/api/v1/cases",
        json={"customer_id": customer["id"], "name": "引擎案例"},
        headers=auth_header(token),
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def _upload(client, token, case_id, filename, content, mime) -> dict:
    resp = client.post(
        "/api/v1/reports/upload",
        data={"case_id": str(case_id)},
        files={"file": (filename, content, mime)},
        headers=auth_header(token),
    )
    return resp


def test_upload_pdf_page_limit_422(client, alice_token):
    """用例6：页数 >30 → 422 提示拆分（provider 无关，默认 mock 模式即可验证）。"""
    case_id = _setup_case(client, alice_token)
    pdf31 = ocr_fixtures.make_text_pdf([["WBC 6.2 10^9/L 3.5-9.5"]] * 31)
    resp = _upload(client, alice_token, case_id, "超厚报告.pdf", pdf31, "application/pdf")
    assert resp.status_code == 422, resp.text
    assert "页数超限" in resp.json()["message"]
    assert "拆分" in resp.json()["message"]


def test_upload_broken_pdf_not_blocked_at_upload(client, alice_token):
    """损坏 PDF 不在上传侧拦截（页数读取失败放行，解析阶段转 failed）。"""
    case_id = _setup_case(client, alice_token)
    resp = _upload(
        client, alice_token, case_id, "坏文件.pdf", b"%PDF-1.4 not a real pdf", "application/pdf"
    )
    assert resp.status_code == 201, resp.text


def test_broken_pdf_fails_not_500_in_rapidocr_mode(client, alice_token, rapidocr_mode):
    """rapidocr 模式损坏 PDF：解析转 failed（可重试），绝不 500。"""
    case_id = _setup_case(client, alice_token)
    resp = _upload(
        client, alice_token, case_id, "损坏件.pdf", b"%PDF-1.4 garbage bytes", "application/pdf"
    )
    assert resp.status_code == 201, resp.text
    task = resp.json()["ocr_task"]
    assert task["status"] == "failed"
    assert "无法解析" in (task["error"] or "")

    # 重试链路可用：换有效文本层 PDF 重新解析前先构造（重试仍失败属预期，验证不 500 即可）
    resp = client.post(
        f"/api/v1/ocr/tasks/{task['id']}/retry", headers=auth_header(alice_token)
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "failed"


def test_rapidocr_text_pdf_needs_review_and_gate(client, alice_token, rapidocr_mode):
    """用例5+6：字段校验（单位非法）/跨页同名 → needs_review；门禁保留。

    - WBC 6.2（p1）/WBC 7.1（p2）：同名跨页 → 两行均 needs_review；
    - UA 300 mg/kg：值在参考范围内（flag=normal）但单位不在字典 → needs_review；
    - HGB 135 g/L：全过 → needs_review=False；
    - 任务 waiting_review；存在未处置行 → confirm 409（门禁不因引擎升级跳过）。
    """
    case_id = _setup_case(client, alice_token)
    pdf_bytes = ocr_fixtures.make_text_pdf(
        [
            ["WBC 6.2 10^9/L 3.5-9.5", "UA 300 mg/kg 208-428"],
            ["WBC 7.1 10^9/L 3.5-9.5", "HGB 135 g/L 115-150"],
        ]
    )
    resp = _upload(client, alice_token, case_id, "电子两页.pdf", pdf_bytes, "application/pdf")
    assert resp.status_code == 201, resp.text
    task = resp.json()["ocr_task"]
    assert task["status"] == "waiting_review"
    assert task["engine"] == "rapidocr/pdf-text-layer"
    assert task["is_demo"] is True

    detail = client.get(
        f"/api/v1/ocr/tasks/{task['id']}", headers=auth_header(alice_token)
    ).json()
    rows = {(r["raw_name"], r["raw_value"]): r for r in detail["indicators"]}
    assert len(detail["indicators"]) == 4

    # 跨页同名：两行保留且均 needs_review（人工裁决，不自动取舍）
    assert rows[("WBC", "6.2")]["needs_review"] is True
    assert rows[("WBC", "7.1")]["needs_review"] is True

    # 单位非法：值在范围内 flag=normal，但公共层单位校验触发 needs_review
    ua = rows[("UA", "300")]
    assert ua["flag"] == "normal"
    assert ua["needs_review"] is True
    assert ua["normalized_indicator_id"] is not None  # UA 别名精确映射不受影响

    # 全过行：无需校验
    hgb = rows[("HGB", "135")]
    assert hgb["flag"] == "normal"
    assert hgb["needs_review"] is False
    assert hgb["normalized_value"] == 135.0

    # 引擎原始输出快照 + 演示态标注
    assert all(r["ocr_original"].get("value") for r in detail["indicators"])
    assert detail["result"]["is_demo"] is True
    assert detail["result"]["disclaimer"]
    assert detail["result"]["paths"] == ["pdf-text", "pdf-text"]

    # 人工校验门禁保留：存在未处置行 → 409
    resp = client.post(
        f"/api/v1/ocr/tasks/{task['id']}/confirm", headers=auth_header(alice_token)
    )
    assert resp.status_code == 409
    assert "未处置" in resp.json()["message"]
