"""OCR 报告勾选参与 AI 分析（用户 2026-12-04 需求）。

calculable 任务带 selected_for_analysis（默认 true）；PATCH /ocr/tasks/{id}/selection 仅 calculable
可改（否则 409）、他人任务 404、审计留痕；取消勾选的报告**全链路不参与**（用户拍板）：AI 分析输入
快照 / 触发前置 / 指标 Tab / 发布门禁 / 可计算计数只看勾选任务，重新勾选即恢复；全部取消时 409 文案
提示勾选；迁移 0015 升降级（独立 schema 真实 alembic）。
"""
import sqlalchemy as sa
from alembic import command

from app.db.base import SessionLocal
from app.models.ai_analysis_task import AiAnalysisTask
from tests.conftest import auth_header
from tests.test_admin_console import _audit_exists
from tests.test_ai_full_analysis import _full_task
from tests.test_migration_0014 import (
    _cfg,
    _column_meta,
    _columns,
    _connect_schema,
    mig_schema,  # noqa: F401 夹具
)
from tests.test_state_api import _make_calculable, _setup_case, _upload


def _select(client, token, task_id: int, selected: bool):
    return client.patch(
        f"/api/v1/ocr/tasks/{task_id}/selection",
        json={"selected": selected},
        headers=auth_header(token),
    )


def _indicator_task_ids(client, token, case_id: int) -> set[int]:
    rows = client.get(
        f"/api/v1/cases/{case_id}/indicators", headers=auth_header(token)
    ).json()["rows"]
    return {r["source_task_id"] for r in rows}


# ---------------------------------------------------------------- 默认与接口


def test_calculable_task_selected_by_default(client, alice_token):
    _, case_id = _setup_case(client, alice_token, name="勾选默认客户")
    task_id = _make_calculable(client, alice_token, case_id)
    item = next(
        t
        for t in client.get("/api/v1/ocr/tasks", headers=auth_header(alice_token)).json()["items"]
        if t["id"] == task_id
    )
    assert item["selected_for_analysis"] is True
    detail = client.get(f"/api/v1/ocr/tasks/{task_id}", headers=auth_header(alice_token)).json()
    assert detail["selected_for_analysis"] is True


def test_selection_rejected_for_non_calculable_and_hidden_for_others(
    client, alice_token, bob_token
):
    _, case_id = _setup_case(client, alice_token, name="勾选权限客户")
    task_id = _upload(client, alice_token, case_id)  # 未确认校验：不可设置
    resp = _select(client, alice_token, task_id, False)
    assert resp.status_code == 409, resp.text
    resp = _select(client, bob_token, task_id, False)
    assert resp.status_code == 404


# ---------------------------------------------------------------- 全链路一致


def test_deselected_report_excluded_everywhere_and_reselect_restores(client, alice_token):
    _, case_id = _setup_case(client, alice_token, name="勾选全链路客户")
    t1 = _make_calculable(client, alice_token, case_id)
    t2 = _make_calculable(client, alice_token, case_id)
    assert _indicator_task_ids(client, alice_token, case_id) == {t1, t2}

    resp = _select(client, alice_token, t2, False)
    assert resp.status_code == 200, resp.text
    assert resp.json()["selected_for_analysis"] is False
    assert _audit_exists("ocr_task_selection_changed", t2)

    # 指标 Tab 只看勾选任务
    assert _indicator_task_ids(client, alice_token, case_id) == {t1}
    # AI 分析输入快照只含 t1 的指标行
    resp = client.post(f"/api/v1/cases/{case_id}/ai-analysis", headers=auth_header(alice_token))
    assert resp.status_code == 200, resp.text
    task = _full_task(case_id)
    assert task.status == "succeeded", task.error
    assert {o["source"]["task_id"] for o in task.input_snapshot["indicators"]} == {t1}

    # 重新勾选即恢复（不触发重算：既有结果快照不变）
    resp = _select(client, alice_token, t2, True)
    assert resp.status_code == 200, resp.text
    assert _indicator_task_ids(client, alice_token, case_id) == {t1, t2}


def test_all_deselected_blocks_analysis_with_hint(client, alice_token):
    _, case_id = _setup_case(client, alice_token, name="勾选全不选客户")
    task_id = _make_calculable(client, alice_token, case_id)
    assert _select(client, alice_token, task_id, False).status_code == 200

    resp = client.post(f"/api/v1/cases/{case_id}/ai-analysis", headers=auth_header(alice_token))
    assert resp.status_code == 409, resp.text
    assert resp.json()["code"] == "conflict" and "勾选" in resp.json()["message"]

    state = client.get(f"/api/v1/cases/{case_id}/state", headers=auth_header(alice_token)).json()
    assert state["calculable_task_count"] == 0 and state["calculated"] is False

    body = client.get(f"/api/v1/cases/{case_id}/report", headers=auth_header(alice_token)).json()
    gate = {g["key"]: g for g in body["gate"]}
    assert gate["indicators_confirmed"]["passed"] is False
    assert "勾选" in gate["indicators_confirmed"]["message"]


# ---------------------------------------------------------------- 迁移 0015


def test_migration_0015_selection_column_roundtrip(mig_schema):  # noqa: F811
    command.upgrade(_cfg(), "0014_knowledge_evidence")
    with _connect_schema() as c:
        assert "selected_for_analysis" not in _columns(c, "ocr_tasks")
    command.upgrade(_cfg(), "0015_ocr_task_selection")
    with _connect_schema() as c:
        assert "selected_for_analysis" in _columns(c, "ocr_tasks")
        default, nullable = _column_meta(c, "ocr_tasks", "selected_for_analysis")
        assert default in ("true", "true::boolean") and nullable == "NO"
        version = c.execute(sa.text("SELECT version_num FROM alembic_version")).scalar_one()
        assert version == "0015_ocr_task_selection"
    command.downgrade(_cfg(), "0014_knowledge_evidence")
    with _connect_schema() as c:
        assert "selected_for_analysis" not in _columns(c, "ocr_tasks")


def test_snapshot_source_tasks_helper_unchanged(client, alice_token):
    """既有行为特征化：未动勾选时快照含全部 calculable 任务（两份报告）。"""
    _, case_id = _setup_case(client, alice_token, name="勾选特征化客户")
    t1 = _make_calculable(client, alice_token, case_id)
    t2 = _make_calculable(client, alice_token, case_id)
    resp = client.post(f"/api/v1/cases/{case_id}/ai-analysis", headers=auth_header(alice_token))
    assert resp.status_code == 200, resp.text
    task = _full_task(case_id)
    assert {o["source"]["task_id"] for o in task.input_snapshot["indicators"]} == {t1, t2}
    with SessionLocal() as db:
        assert db.scalar(
            sa.select(sa.func.count()).select_from(AiAnalysisTask).where(
                AiAnalysisTask.case_id == case_id
            )
        ) >= 1
