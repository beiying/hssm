"""Admin-console Prompt 模板服务：版本管理 + 运行时加载（DB 优先，代码回退）。

管理台整段模板可编辑（用户拍板，不做固定合规段拆分）——医学红线由代码层
兜底：禁词后置校验与输出完整性校验不随模板可改（见 deepseek_provider），
激活前可用试运行对真实案例预览输出。转正（is_demo=false）须挂
approval_records 台账（③节实现）。
"""
from datetime import UTC, datetime
from types import SimpleNamespace

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai.provider import get_llm_provider
from app.audit import logger as audit
from app.models.analysis_case import AnalysisCase
from app.models.prompt_template import (
    KEYS,
    PLACEHOLDER,
    STATUS_ACTIVE,
    STATUS_DRAFT,
    STATUS_RETIRED,
    SYSTEM_KEYS,
    PromptTemplate,
)
from app.models.user import User

MAX_CONTENT = 20000


def _now() -> datetime:
    return datetime.now(UTC)


def _not_found(message: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail={"code": "not_found", "message": message},
    )


def _validation_error(message: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        detail={"code": "validation_error", "message": message},
    )


def _conflict(message: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail={"code": "conflict", "message": message},
    )


# ---------------------------------------------------------------- 查询


def list_active(db: Session) -> list[PromptTemplate]:
    return list(
        db.scalars(
            select(PromptTemplate)
            .where(
                PromptTemplate.status == STATUS_ACTIVE,
                PromptTemplate.key.in_(KEYS),
            )
            .order_by(PromptTemplate.key)
        ).all()
    )


def list_versions(db: Session, key: str) -> list[PromptTemplate]:
    if key not in KEYS:
        raise _not_found(f"未知模板 key：{key}")
    return list(
        db.scalars(
            select(PromptTemplate)
            .where(PromptTemplate.key == key)
            .order_by(PromptTemplate.version.desc())
        ).all()
    )


def _get_version(db: Session, key: str, version: int) -> PromptTemplate:
    row = db.scalar(
        select(PromptTemplate).where(
            PromptTemplate.key == key, PromptTemplate.version == version
        )
    )
    if row is None:
        raise _not_found(f"模板 {key} 无版本 {version}")
    return row


# ---------------------------------------------------------------- 版本管理


def create_version(db: Session, user: User, key: str, content: str) -> PromptTemplate:
    """新建草稿版本。新建一律正式（is_demo=false，不继承 active 行）——Prompt 纳入
    「管理员上传即正式」政策（用户 2026-12-01 拍板）：Prompt 是指令文本不含医学结论，
    禁词 / 契约墙 / 引用接地在代码层不随模板可改；存量演示版本的标注如实保留。"""
    if key not in KEYS:
        raise _not_found(f"未知模板 key：{key}")
    if not (content or "").strip():
        raise _validation_error("模板内容不能为空")
    if len(content) > MAX_CONTENT:
        raise _validation_error(f"模板内容超过上限（{MAX_CONTENT} 字符）")
    if key not in SYSTEM_KEYS and PLACEHOLDER not in content:
        raise _validation_error(
            f"用户消息模板必须包含 {PLACEHOLDER} 占位符（渲染时注入上下文 JSON）"
        )

    next_version = (
        db.scalar(
            select(func.max(PromptTemplate.version)).where(PromptTemplate.key == key)
        )
        or 0
    ) + 1
    row = PromptTemplate(
        key=key,
        content=content,
        version=next_version,
        status=STATUS_DRAFT,
        is_demo=False,
        created_by=user.id,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    audit.record(
        db,
        event_type=audit.EVENT_PROMPT_VERSION_CREATED,
        user_id=user.id,
        entity_type="prompt_template",
        entity_id=row.id,
        meta={"key": key, "version": next_version, "content_chars": len(content)},
    )
    return row


def activate(db: Session, user: User, key: str, version: int) -> PromptTemplate:
    """激活版本：同 key 旧 active 行转 retired（单 active 原子流转）。"""
    if key not in KEYS:
        raise _not_found(f"未知模板 key：{key}")
    row = _get_version(db, key, version)
    previous = [
        r.version
        for r in db.scalars(
            select(PromptTemplate).where(
                PromptTemplate.key == key, PromptTemplate.status == STATUS_ACTIVE
            )
        ).all()
    ]
    for old in db.scalars(
        select(PromptTemplate).where(
            PromptTemplate.key == key, PromptTemplate.status == STATUS_ACTIVE
        )
    ).all():
        old.status = STATUS_RETIRED
    row.status = STATUS_ACTIVE
    row.activated_by = user.id
    row.activated_at = _now()
    db.commit()
    db.refresh(row)
    audit.record(
        db,
        event_type=audit.EVENT_PROMPT_ACTIVATED,
        user_id=user.id,
        entity_type="prompt_template",
        entity_id=row.id,
        meta={"key": key, "version": version, "previous_active": previous},
    )
    return row


def delete_version(db: Session, user: User, key: str, version: int) -> dict:
    """物理删除非 active 版本（draft / retired）；active 拒绝（须先激活其他版本）。

    分析任务仅快照版本号，无 FK；删历史版本不影响已跑任务追溯。新建版本仍按
    现存 max(version)+1；若删的是当前最大号，该号可被下一次新建复用。
    """
    if key not in KEYS:
        raise _not_found(f"未知模板 key：{key}")
    row = _get_version(db, key, version)
    if row.status == STATUS_ACTIVE:
        raise _conflict("当前激活版本不可删除；请先激活其他版本后再删")
    row_id = row.id
    content_chars = len(row.content)
    was_status = row.status
    db.delete(row)
    db.commit()
    audit.record(
        db,
        event_type=audit.EVENT_PROMPT_VERSION_DELETED,
        user_id=user.id,
        entity_type="prompt_template",
        entity_id=row_id,
        meta={
            "key": key,
            "version": version,
            "status": was_status,
            "content_chars": content_chars,
        },
    )
    return {
        "id": row_id,
        "key": key,
        "version": version,
        "deleted": True,
        "status": was_status,
    }


# ---------------------------------------------------------------- 运行时加载


def load_active_prompts(
    db: Session,
) -> tuple[dict[str, str | None], dict[str, int | None]]:
    """G6 解释任务的模板槽位。

    ai_explanation_system / ai_explanation_user 已退役（2026-12-16），不再读库。
    两个槽位恒为 None，Provider 使用代码内置提示词。仅历史 explanation 任务重试会走到这里。
    """
    del db  # 签名保留：调用方仍传入 Session
    return (
        {"system_prompt": None, "user_template": None},
        {"system": None, "user": None},
    )


def load_active_full_analysis_prompts(
    db: Session,
) -> tuple[dict[str, dict[str, str | None]], dict[str, int | None]]:
    """full_analysis 三段模板加载（AI-triple-engine）。

    返回 ({stage: {"system": str|None, "user": str|None}}, {key: version|None})；
    None 槽位回退 app/ai/prompts.py 代码默认（表空不断管道）。
    """
    from app.models.prompt_template import FULL_ANALYSIS_KEYS

    # key → (stage, 槽位)
    slot_of = {
        "full_analysis_state_system": ("state", "system"),
        "full_analysis_state_user": ("state", "user"),
        "full_analysis_decision_system": ("decision", "system"),
        "full_analysis_decision_user": ("decision", "user"),
        "full_analysis_knowledge_system": ("knowledge", "system"),
        "full_analysis_knowledge_user": ("knowledge", "user"),
    }
    prompts: dict[str, dict[str, str | None]] = {
        "state": {"system": None, "user": None},
        "decision": {"system": None, "user": None},
        "knowledge": {"system": None, "user": None},
    }
    versions: dict[str, int | None] = {key: None for key in FULL_ANALYSIS_KEYS}
    rows = db.scalars(
        select(PromptTemplate).where(
            PromptTemplate.status == STATUS_ACTIVE,
            PromptTemplate.key.in_(FULL_ANALYSIS_KEYS),
        )
    ).all()
    for row in rows:
        versions[row.key] = row.version
        stage, slot = slot_of[row.key]
        prompts[stage][slot] = row.content
    return prompts, versions


# ---------------------------------------------------------------- 试运行


def dry_run(
    db: Session, user: User, key: str, version: int, case_id: int
) -> dict:
    """对指定案例用该模板版本真实调用一次 Provider：不落任务表，只写审计。

    真实 Provider 时为一次真实 API 调用（成本非零，界面须提示）。
    """
    if key not in KEYS:
        raise _not_found(f"未知模板 key：{key}")
    row = _get_version(db, key, version)
    case = db.get(AnalysisCase, case_id)
    if case is None:
        raise _not_found(f"AI分析 {case_id} 不存在")

    from app.ai.service import build_context  # 局部导入避免 ai.service ↔ 本模块环

    try:
        context = build_context(db, SimpleNamespace(case_id=case_id))
    except RuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "conflict",
                "message": f"无法组装试运行上下文：{exc}",
            },
        ) from exc

    prompts, _ = load_active_prompts(db)
    if key in SYSTEM_KEYS:
        prompts["system_prompt"] = row.content
    else:
        prompts["user_template"] = row.content
    provider = get_llm_provider()
    output = provider.generate(context, **prompts)
    audit.record(
        db,
        event_type=audit.EVENT_PROMPT_DRY_RUN,
        user_id=user.id,
        entity_type="analysis_case",
        entity_id=case_id,
        meta={"key": key, "version": version, "model_version": provider.model_version},
    )
    return {
        "model_version": provider.model_version,
        "provider_is_demo": provider.is_demo,
        "prompt_key": key,
        "prompt_version": version,
        "output": output,
    }
