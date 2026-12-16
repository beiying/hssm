"""Admin-console 第①步：require_admin 门禁 + 迁移 0011（prompt 入库）+ Provider 模板注入。

覆盖：401/403/200 门禁、迁移种子（prompt v1 与代码模板一致）、Prompt 版本管理 API、
DB 模板优先/表空回退、AI 任务落 prompt 版本、试运行不落任务表只写审计。
管理员夹具（admin_id/admin_token）见 conftest.py。
"""
from types import SimpleNamespace

import sqlalchemy as sa

from app.db.base import SessionLocal
from app.models.ai_analysis_task import AiAnalysisTask
from app.models.audit_log import AuditLog
from app.models.prompt_template import (
    FULL_ANALYSIS_KEYS,
    FULL_KNOWLEDGE_USER_KEY,
    FULL_STATE_SYSTEM_KEY,
    FULL_STATE_USER_KEY,
    KEY_SYSTEM,
    KEY_USER,
    STATUS_ACTIVE,
    STATUS_DRAFT,
    STATUS_RETIRED,
    PromptTemplate,
)

# 删除用例专用 key（不改动后续 prompt_versions 断言所依赖的 active 版本）
_DELETE_KEY = FULL_KNOWLEDGE_USER_KEY
# 版本增删改用例用 state user（v1 active）；测完恢复，避免把 active 抬到 v2
_MANAGE_KEY = FULL_STATE_USER_KEY
_DELETE_CONTENT = "delete-test {{context_json}}"
from tests.conftest import auth_header
from tests.test_ai_analysis_api import _prepared_case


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


# ---------------------------------------------------------------- 门禁（验收 1）


def test_admin_requires_login(client):
    resp = client.get("/api/v1/admin/ai-config")
    assert resp.status_code == 401


def test_admin_forbidden_for_doctor(client, alice_token):
    resp = client.get("/api/v1/admin/ai-config", headers=auth_header(alice_token))
    assert resp.status_code == 403


def test_admin_ai_config_visible_to_admin(client, admin_token):
    resp = client.get("/api/v1/admin/ai-config", headers=auth_header(admin_token))
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["ai_provider"] == "local_demo"  # conftest 钉死的测试基线
    assert isinstance(body["deepseek_key_configured"], bool)
    # 密钥原文绝不出现（掩码或空）
    assert "sk-02" not in resp.text


# ---------------------------------------------------------------- 迁移 0011（验收：种子与结构）


def test_prompt_templates_seeded_from_code(client):
    with SessionLocal() as db:
        # 只断言迁移种子行（version=1 且无操作人），不依赖表内其他测试产生的行
        rows = db.scalars(
            sa.select(PromptTemplate).where(
                PromptTemplate.version == 1, PromptTemplate.created_by.is_(None)
            )
        ).all()
    by_key = {r.key: r for r in rows}
    # 0019 起 G6 两 key 已删除；现存 v1 种子只剩三引擎六 key
    assert set(by_key) == set(FULL_ANALYSIS_KEYS)
    assert KEY_SYSTEM not in by_key and KEY_USER not in by_key
    # Knowledge-evidence-mode（迁移 0014）：三个 full_analysis *_system key 的 v1 已转 retired，
    # active 为 v2（is_demo=false，用户 12-01 拍板 Prompt 纳入「上传即正式」）；其余 v1 仍 active
    from app.ai.prompts import FULL_SYSTEM_PROMPTS

    retired_keys = set(FULL_SYSTEM_PROMPTS)
    for key, row in by_key.items():
        assert row.is_demo is True  # v1 种子行一律演示态（历史如实）
        assert row.status == (STATUS_RETIRED if key in retired_keys else STATUS_ACTIVE), key
    # v2 正式版 active 且内容 = 代码默认（迁移 import 常量，同步保证）
    with SessionLocal() as db:
        for key, code_text in FULL_SYSTEM_PROMPTS.items():
            active = db.scalar(
                sa.select(PromptTemplate).where(
                    PromptTemplate.key == key, PromptTemplate.status == STATUS_ACTIVE
                )
            )
            assert active is not None and active.version == 2, key
            assert active.is_demo is False
            assert active.content == code_text


def test_migration_columns_exist(client):
    with SessionLocal() as db:
        for table, column in (
            ("state_rules", "created_by"),
            ("risk_rules", "created_by"),
            ("intervention_rules", "created_by"),
            ("knowledge_documents", "content"),
            ("ai_analysis_tasks", "prompt_versions"),
        ):
            found = db.execute(
                sa.text(
                    "SELECT 1 FROM information_schema.columns "
                    "WHERE table_name = :t AND column_name = :c"
                ),
                {"t": table, "c": column},
            ).scalar()
            assert found, f"{table}.{column} 缺失"


# ---------------------------------------------------------------- Prompt 管理 API


def test_list_prompts(client, admin_token):
    resp = client.get("/api/v1/admin/prompts", headers=auth_header(admin_token))
    assert resp.status_code == 200, resp.text
    items = {p["key"]: p for p in resp.json()}

    assert set(items) == set(FULL_ANALYSIS_KEYS)
    assert KEY_SYSTEM not in items and KEY_USER not in items
    assert items[FULL_STATE_SYSTEM_KEY]["active_version"] == 2
    assert items[FULL_STATE_SYSTEM_KEY]["is_demo"] is False


def test_create_version_validates_input(client, admin_token):
    # user 模板缺占位符 → 422
    resp = client.post(
        f"/api/v1/admin/prompts/{_MANAGE_KEY}/versions",
        json={"content": "缺少占位符的模板"},
        headers=auth_header(admin_token),
    )
    assert resp.status_code == 422
    assert "占位符" in resp.json()["message"]
    # 空内容 → 422
    resp = client.post(
        f"/api/v1/admin/prompts/{_MANAGE_KEY}/versions",
        json={"content": "  "},
        headers=auth_header(admin_token),
    )
    assert resp.status_code == 422
    # 未知 key 与已退役的 G6 key → 404
    for key in ("unknown_key", KEY_SYSTEM, KEY_USER):
        resp = client.post(
            f"/api/v1/admin/prompts/{key}/versions",
            json={"content": "x{{context_json}}"},
            headers=auth_header(admin_token),
        )
        assert resp.status_code == 404, key


def test_create_and_activate_prompt_version(client, admin_token):
    # 新建 v2（draft）→ 激活 → 同 key 单 active、v1 retired、审计双落；结束恢复 v1
    resp = client.post(
        f"/api/v1/admin/prompts/{_MANAGE_KEY}/versions",
        json={"content": "新的用户模板（测试）{{context_json}}"},
        headers=auth_header(admin_token),
    )
    assert resp.status_code == 200, resp.text
    created = resp.json()
    assert created["version"] == 2
    assert created["status"] == STATUS_DRAFT

    resp = client.get(
        f"/api/v1/admin/prompts/{_MANAGE_KEY}/versions",
        headers=auth_header(admin_token),
    )
    assert resp.status_code == 200
    assert len(resp.json()) == 2

    resp = client.post(
        f"/api/v1/admin/prompts/{_MANAGE_KEY}/2/activate",
        headers=auth_header(admin_token),
    )
    assert resp.status_code == 200, resp.text
    try:
        with SessionLocal() as db:
            rows = db.scalars(
                sa.select(PromptTemplate).where(PromptTemplate.key == _MANAGE_KEY)
            ).all()
        statuses = {r.version: r.status for r in rows}
        assert statuses == {1: STATUS_RETIRED, 2: STATUS_ACTIVE}
        assert _audit_exists("prompt_version_created", created["id"])
        v2_row = next(r for r in rows if r.version == 2)
        assert _audit_exists("prompt_activated", v2_row.id)
    finally:
        client.post(
            f"/api/v1/admin/prompts/{_MANAGE_KEY}/1/activate",
            headers=auth_header(admin_token),
        )
        client.delete(
            f"/api/v1/admin/prompts/{_MANAGE_KEY}/2",
            headers=auth_header(admin_token),
        )


def test_activate_missing_version_404(client, admin_token):
    resp = client.post(
        f"/api/v1/admin/prompts/{_MANAGE_KEY}/99/activate",
        headers=auth_header(admin_token),
    )
    assert resp.status_code == 404


def test_delete_prompt_version_draft_and_retired(client, admin_token):
    """非 active（draft / retired）可物理删除；审计留痕；专用 key 不污染其他用例。"""
    # —— draft ——
    created = client.post(
        f"/api/v1/admin/prompts/{_DELETE_KEY}/versions",
        json={"content": _DELETE_CONTENT},
        headers=auth_header(admin_token),
    ).json()
    draft_ver = created["version"]
    resp = client.delete(
        f"/api/v1/admin/prompts/{_DELETE_KEY}/{draft_ver}",
        headers=auth_header(admin_token),
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["deleted"] is True
    assert body["version"] == draft_ver
    assert body["status"] == STATUS_DRAFT
    assert _audit_exists("prompt_version_deleted", created["id"])
    versions = client.get(
        f"/api/v1/admin/prompts/{_DELETE_KEY}/versions",
        headers=auth_header(admin_token),
    ).json()
    assert all(v["version"] != draft_ver for v in versions)

    # —— retired：直插一条 retired（不改 active，避免干扰后续 prompt_versions 断言）——
    with SessionLocal() as db:
        max_ver = (
            db.scalar(
                sa.select(sa.func.max(PromptTemplate.version)).where(
                    PromptTemplate.key == _DELETE_KEY
                )
            )
            or 0
        )
        orphan = PromptTemplate(
            key=_DELETE_KEY,
            content=_DELETE_CONTENT + " retired-orphan",
            version=max_ver + 1,
            status=STATUS_RETIRED,
            is_demo=False,
        )
        db.add(orphan)
        db.commit()
        db.refresh(orphan)
        orphan_ver = orphan.version
        orphan_id = orphan.id
    resp = client.delete(
        f"/api/v1/admin/prompts/{_DELETE_KEY}/{orphan_ver}",
        headers=auth_header(admin_token),
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == STATUS_RETIRED
    assert _audit_exists("prompt_version_deleted", orphan_id)
    with SessionLocal() as db:
        gone = db.get(PromptTemplate, orphan_id)
        active = db.scalar(
            sa.select(PromptTemplate).where(
                PromptTemplate.key == _DELETE_KEY,
                PromptTemplate.status == STATUS_ACTIVE,
            )
        )
    assert gone is None
    assert active is not None


def test_delete_prompt_version_active_blocked(client, admin_token):
    active = client.get(
        "/api/v1/admin/prompts", headers=auth_header(admin_token)
    ).json()
    row = next(p for p in active if p["key"] == FULL_STATE_SYSTEM_KEY)
    resp = client.delete(
        f"/api/v1/admin/prompts/{FULL_STATE_SYSTEM_KEY}/{row['active_version']}",
        headers=auth_header(admin_token),
    )
    assert resp.status_code == 409
    assert "激活" in resp.json()["message"]


def test_delete_prompt_version_missing_404(client, admin_token):
    resp = client.delete(
        f"/api/v1/admin/prompts/{_DELETE_KEY}/99",
        headers=auth_header(admin_token),
    )
    assert resp.status_code == 404


def test_delete_prompt_version_forbidden_for_doctor(client, alice_token):
    resp = client.delete(
        f"/api/v1/admin/prompts/{_DELETE_KEY}/1",
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 403


# ---------------------------------------------------------------- DB 模板优先 / 回退


def test_load_active_prompts_ignores_retired_explanation_keys(client):
    """G6 两 key 即使被写回 active 行，解释链路也不再加载。"""
    from app.services.prompt_service import load_active_prompts

    with SessionLocal() as db:
        db.add(
            PromptTemplate(
                key=KEY_SYSTEM,
                content="不应被加载",
                version=1,
                status=STATUS_ACTIVE,
                is_demo=True,
            )
        )
        db.commit()
        try:
            prompts, versions = load_active_prompts(db)
            assert prompts == {"system_prompt": None, "user_template": None}
            assert versions == {"system": None, "user": None}
        finally:
            db.execute(
                sa.delete(PromptTemplate).where(
                    PromptTemplate.key.in_((KEY_SYSTEM, KEY_USER))
                )
            )
            db.commit()


def test_load_active_prompts_fallback_when_no_active(client):
    """无 active 行时回退代码默认（None = Provider 用内置模板）。"""
    from app.services.prompt_service import load_active_prompts

    with SessionLocal() as db:
        rows = db.scalars(sa.select(PromptTemplate)).all()
        saved = [(r.id, r.status) for r in rows]
        for r in rows:
            r.status = STATUS_RETIRED
        db.commit()
        try:
            prompts, versions = load_active_prompts(db)
            assert prompts == {"system_prompt": None, "user_template": None}
            assert versions == {"system": None, "user": None}
        finally:  # 恢复会话共享库状态
            for row_id, status in saved:
                db.get(PromptTemplate, row_id).status = status
            db.commit()


# ---------------------------------------------------------------- Provider 注入（单元）


class _FakeResponse:
    def __init__(self, payload: dict):
        self._payload = payload

    def raise_for_status(self) -> None:
        pass

    def json(self) -> dict:
        return self._payload


class _CapturingClient:
    """捕获 messages 的假 httpx.Client；返回一份合法的最小输出。"""

    def __init__(self):
        self.calls: list[dict] = []

    def post(self, url: str, headers: dict, json: dict) -> _FakeResponse:
        self.calls.append(json)
        content = (
            '{"explanations": ['
            '{"system": "metabolic", "dimension": "clinical", '
            '"content": "代谢系统解释，须经医生审核", "citation_refs": [1]},'
            '{"system": "metabolic", "dimension": "functional", '
            '"content": "功能视角解释，须经医生审核", "citation_refs": []},'
            '{"system": "metabolic", "dimension": "longevity", '
            '"content": "长寿视角解释，须经医生审核", "citation_refs": []}'
            '], "customer_draft": "话术草稿，须经医生审核"}'
        )
        return _FakeResponse({"choices": [{"message": {"content": content}}]})

    def close(self) -> None:
        pass


def _deepseek_context() -> dict:
    chunk = {
        "document_id": 1,
        "chunk_id": 11,
        "title": "演示文档",
        "version": "demo-1",
        "page": 1,
        "section": "1.1",
        "content": "演示片段内容",
        "is_demo": True,
    }
    return {
        "case_id": 1,
        "case_name": "测试案例",
        "rule_set_version": "demo-state-1",
        "systems": [
            {
                "system": "metabolic",
                "system_name": "代谢",
                "state": "subhealth",
                "state_label": "亚健康",
                "hit_rules": [],
                "indicators": [],
            }
        ],
        "retrieval": {"metabolic": [chunk]},
    }


def test_deepseek_uses_injected_prompts(client, monkeypatch):
    from app.ai.deepseek_provider import DeepSeekProvider

    monkeypatch.setattr(
        "app.core.config.get_settings",
        lambda: SimpleNamespace(
            deepseek_api_key="sk-test",
            deepseek_model="deepseek-chat",
            deepseek_base_url="https://api.test/v1",
            ai_llm_timeout_seconds=5,
            ai_llm_max_retries=0,
        ),
    )
    fake = _CapturingClient()
    provider = DeepSeekProvider(client=fake)
    result = provider.generate(
        _deepseek_context(),
        system_prompt="自定义系统提示",
        user_template="前缀{{context_json}}后缀",
    )
    assert len(fake.calls) == 1
    messages = fake.calls[0]["messages"]
    assert messages[0]["content"] == "自定义系统提示"
    assert messages[1]["content"].startswith("前缀")
    assert messages[1]["content"].endswith("后缀")
    assert "待解释系统" in messages[1]["content"]  # 上下文 JSON 已注入占位符
    assert result["customer_draft"].startswith("【AI 生成话术草稿")


def test_deepseek_defaults_without_injection(client, monkeypatch):
    """不注入时行为与现状一致：代码内置系统提示 + 纯上下文 JSON 用户消息。"""
    from app.ai.deepseek_provider import _SYSTEM_PROMPT, DeepSeekProvider

    monkeypatch.setattr(
        "app.core.config.get_settings",
        lambda: SimpleNamespace(
            deepseek_api_key="sk-test",
            deepseek_model="deepseek-chat",
            deepseek_base_url="https://api.test/v1",
            ai_llm_timeout_seconds=5,
            ai_llm_max_retries=0,
        ),
    )
    fake = _CapturingClient()
    provider = DeepSeekProvider(client=fake)
    provider.generate(_deepseek_context())
    messages = fake.calls[0]["messages"]
    assert messages[0]["content"] == _SYSTEM_PROMPT
    assert messages[1]["content"].startswith("{")  # 默认模板=纯上下文 JSON


# ---------------------------------------------------------------- AI 任务落 prompt 版本


def test_ai_task_records_prompt_versions(client, alice_token, alice_id):
    """full_analysis 任务记录三段六 key 的执行时点模板版本（追溯）。"""
    _, case_id = _prepared_case(client, alice_token, name="Prompt版本追溯客户")
    resp = client.post(
        f"/api/v1/cases/{case_id}/ai-analysis",
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 200, resp.text
    with SessionLocal() as db:
        task = db.scalars(
            sa.select(AiAnalysisTask)
            .where(AiAnalysisTask.case_id == case_id)
            .order_by(AiAnalysisTask.id.desc())
            .limit(1)
        ).first()
    assert task is not None
    assert task.analysis_type == "full_analysis"
    from app.models.prompt_template import FULL_ANALYSIS_KEYS

    # 迁移种子：三个 *_system key v2 active（0014）、三个 *_user key v1 → 执行时点版本全记录
    from app.ai.prompts import FULL_SYSTEM_PROMPTS

    assert task.prompt_versions == {
        k: (2 if k in FULL_SYSTEM_PROMPTS else 1) for k in FULL_ANALYSIS_KEYS
    }


# ---------------------------------------------------------------- 试运行（不落任务表）


def test_prompt_dry_run_does_not_persist_task(client, admin_token, alice_token):
    _, case_id = _prepared_case(client, alice_token, name="试运行客户")
    # G6 解释链路试运行：dry-run 上下文需规则引擎 State 结果（引擎保留，服务层直调铺数）
    from app.models.analysis_case import AnalysisCase
    from app.services import state_service

    with SessionLocal() as db:
        case = db.get(AnalysisCase, case_id)
        state_service.calculate_case_state(
            db, type("U", (), {"id": case.created_by})(), case
        )
    with SessionLocal() as db:
        before = len(
            db.scalars(
                sa.select(AiAnalysisTask).where(AiAnalysisTask.case_id == case_id)
            ).all()
        )
    resp = client.post(
        f"/api/v1/admin/prompts/{_MANAGE_KEY}/1/dry-run",
        json={"case_id": case_id},
        headers=auth_header(admin_token),
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["model_version"] == "local-demo-1"
    assert "output" in body and "explanations" in body["output"]
    with SessionLocal() as db:
        after = len(
            db.scalars(
                sa.select(AiAnalysisTask).where(AiAnalysisTask.case_id == case_id)
            ).all()
        )
    assert after == before  # 试运行不落任务表
    assert _audit_exists("prompt_dry_run", case_id)
