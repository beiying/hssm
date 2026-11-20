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
    KEY_SYSTEM,
    PLACEHOLDER,
    STATUS_ACTIVE,
    STATUS_DRAFT,
    STATUS_RETIRED,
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


# ---------------------------------------------------------------- 查询


def list_active(db: Session) -> list[PromptTemplate]:
    return list(
        db.scalars(
            select(PromptTemplate)
            .where(PromptTemplate.status == STATUS_ACTIVE)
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
    """新建草稿版本。is_demo 继承当前 active 行（正式态模板的修订保持正式）。"""
    if key not in KEYS:
        raise _not_found(f"未知模板 key：{key}")
    if not (content or "").strip():
        raise _validation_error("模板内容不能为空")
    if len(content) > MAX_CONTENT:
        raise _validation_error(f"模板内容超过上限（{MAX_CONTENT} 字符）")
    if key != KEY_SYSTEM and PLACEHOLDER not in content:
        raise _validation_error(
            f"用户消息模板必须包含 {PLACEHOLDER} 占位符（渲染时注入上下文 JSON）"
        )

    active = db.scalar(
        select(PromptTemplate).where(
            PromptTemplate.key == key, PromptTemplate.status == STATUS_ACTIVE
        )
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
        is_demo=active.is_demo if active else True,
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


# ---------------------------------------------------------------- 运行时加载


def load_active_prompts(
    db: Session,
) -> tuple[dict[str, str | None], dict[str, int | None]]:
    """AI 任务执行前调用：返回注入 Provider 的模板与版本号。

    无 active 行时对应槽位为 None——Provider 回退代码内置模板，管道不中断。
    """
    prompts: dict[str, str | None] = {"system_prompt": None, "user_template": None}
    versions: dict[str, int | None] = {"system": None, "user": None}
    rows = db.scalars(
        select(PromptTemplate).where(
            PromptTemplate.status == STATUS_ACTIVE,
            PromptTemplate.key.in_(KEYS),
        )
    ).all()
    for row in rows:
        if row.key == KEY_SYSTEM:
            prompts["system_prompt"] = row.content
            versions["system"] = row.version
        else:
            prompts["user_template"] = row.content
            versions["user"] = row.version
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
        raise _not_found(f"案例 {case_id} 不存在")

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
    if key == KEY_SYSTEM:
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
