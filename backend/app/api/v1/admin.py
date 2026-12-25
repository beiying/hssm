"""Admin-console API（/admin/*）：统一 require_admin 门禁（最小管理台，非 RBAC）。

第①步范围：AI Provider 配置只读（密钥掩码，不入库不改 .env）+ Prompt
模板管理（列表/版本/新建/激活/试运行）。规则与知识库管理端点随 ②③ 节
并入本路由。医生/健康管理师访问一律 403，既有业务端点零改动。
"""
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from sqlalchemy.orm import Session

from app.api.deps import require_admin
from app.audit import logger as audit
from app.core.config import get_settings
from app.db.base import get_db
from app.knowledge.provider import get_embedding_provider
from app.models.approval_record import (
    ENTITY_INTERVENTION_RULE,
    ENTITY_RISK_RULE,
    ENTITY_STATE_RULE,
)
from app.models.prompt_template import STATUS_ACTIVE
from app.models.knowledge_document import KnowledgeDocument
from app.models.user import User
from app.schemas.admin import (
    ApprovalIn,
    KnowledgeImportIn,
    KnowledgePreviewIn,
    PromptDryRunIn,
    PromptSummaryOut,
    PromptVersionIn,
    PromptVersionOut,
    RuntimeAiSettingsIn,
    SourceName,
)
from app.schemas.citation import DocKind
from app.services import (
    admin_knowledge_service,
    admin_rule_service,
    approval_service,
    prompt_service,
    runtime_settings,
)

router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(require_admin)])


@router.get("/ai-config")
def ai_config(
    user: User = Depends(require_admin), db: Session = Depends(get_db)
) -> dict[str, Any]:
    """当前 AI Provider 配置只读展示；密钥仅掩码，永不返回原文。

    Knowledge-embedding 卡 B：附 embedding 模型 / 维度 / 密钥掩码 / 检索阈值 /
    需重嵌入文档数（维度配置无效时工厂拒绝，需重嵌入数按 None 如实返回）。
    Knowledge-evidence-mode 卡 A：附依据模式 / 文献 top-k / 规则型文档按子类计数。
    """
    settings = get_settings()
    runtime = runtime_settings.resolve_runtime_ai_settings(db)
    key = settings.deepseek_api_key
    embedding_key = settings.embedding_api_key
    try:
        pending = admin_knowledge_service.pending_reembed_count(db)
    except ValueError:  # 配置无效（如维度≠向量列）：配置页仍须可读
        pending = None
    return {
        "ai_provider": settings.ai_provider,
        "evidence_mode": runtime.evidence_mode,
        "knowledge_top_k": runtime.knowledge_top_k,
        "evidence_mode_source": runtime.evidence_mode_source,
        "knowledge_top_k_source": runtime.knowledge_top_k_source,
        "knowledge_min_score_source": runtime.knowledge_min_score_source,
        "rule_doc_counts": admin_knowledge_service.rule_doc_counts(db),
        "embedding_provider": settings.embedding_provider,
        "embedding_model": settings.embedding_model,
        "embedding_dimension": settings.embedding_dimension,
        "embedding_key_configured": bool(embedding_key),
        "embedding_key_masked": f"{embedding_key[:5]}***" if embedding_key else None,
        "knowledge_min_score": runtime.knowledge_min_score,
        "pending_reembed_count": pending,
        "deepseek_model": settings.deepseek_model,
        "deepseek_base_url": settings.deepseek_base_url,
        "ai_llm_timeout_seconds": settings.ai_llm_timeout_seconds,
        "ai_llm_max_retries": settings.ai_llm_max_retries,
        "deepseek_key_configured": bool(key),
        "deepseek_key_masked": f"{key[:5]}***" if key else None,
    }


@router.put("/ai-config/runtime")
def update_runtime_ai_settings(
    payload: RuntimeAiSettingsIn,
    request: Request,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """保存依据模式 / top-k / 检索阈值。库覆盖环境默认；下一次分析与检索生效。"""
    before = runtime_settings.resolve_runtime_ai_settings(db)
    after = runtime_settings.save_runtime_ai_settings(
        db,
        user,
        evidence_mode=payload.evidence_mode,
        knowledge_top_k=payload.knowledge_top_k,
        knowledge_min_score=payload.knowledge_min_score,
    )
    audit.record(
        db,
        event_type=audit.EVENT_RUNTIME_AI_SETTINGS_CHANGED,
        user_id=user.id,
        entity_type="runtime_settings",
        meta={"before": before.as_dict(), "after": after.as_dict()},
        request=request,
    )
    return ai_config(user=user, db=db)


@router.post("/ai-config/runtime/reset")
def reset_runtime_ai_settings(
    request: Request,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """清除三项库覆盖，重新跟随 .env / Settings 默认。"""
    before = runtime_settings.resolve_runtime_ai_settings(db)
    after = runtime_settings.reset_runtime_ai_settings(db)
    audit.record(
        db,
        event_type=audit.EVENT_RUNTIME_AI_SETTINGS_RESET,
        user_id=user.id,
        entity_type="runtime_settings",
        meta={"before": before.as_dict(), "after": after.as_dict()},
        request=request,
    )
    return ai_config(user=user, db=db)


@router.get("/prompts", response_model=list[PromptSummaryOut])
def list_prompts(
    user: User = Depends(require_admin), db: Session = Depends(get_db)
) -> list[PromptSummaryOut]:
    return [
        PromptSummaryOut(
            key=row.key,
            active_version=row.version if row.status == STATUS_ACTIVE else None,
            is_demo=row.is_demo,
            updated_at=row.activated_at or row.created_at,
        )
        for row in prompt_service.list_active(db)
    ]


@router.get("/prompts/{key}/versions", response_model=list[PromptVersionOut])
def list_prompt_versions(
    key: str,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[PromptVersionOut]:
    return prompt_service.list_versions(db, key)


@router.post("/prompts/{key}/versions", response_model=PromptVersionOut)
def create_prompt_version(
    key: str,
    payload: PromptVersionIn,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> PromptVersionOut:
    return prompt_service.create_version(db, user, key, payload.content)


@router.post("/prompts/{key}/{version}/activate", response_model=PromptVersionOut)
def activate_prompt_version(
    key: str,
    version: int,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> PromptVersionOut:
    return prompt_service.activate(db, user, key, version)


@router.delete("/prompts/{key}/{version}")
def delete_prompt_version(
    key: str,
    version: int,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    """物理删除非 active 版本；active → 409。"""
    return prompt_service.delete_version(db, user, key, version)


@router.post("/prompts/{key}/{version}/dry-run")
def dry_run_prompt(
    key: str,
    version: int,
    payload: PromptDryRunIn,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    """试运行：对该案例真实调用一次 Provider，预览输出与校验结果。"""
    return prompt_service.dry_run(db, user, key, version, payload.case_id)


# ---------------------------------------------------------------- 规则管理（②）


@router.get("/rules/{family}")
def list_rules(
    family: str,
    q: str | None = None,
    is_demo: bool | None = None,
    rule_status: str | None = None,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[dict]:
    """按 code 分组列出规则（active 行为代表；无 active 取最新行）。"""
    return admin_rule_service.list_rules(db, family, q=q, is_demo=is_demo,
                                         rule_status=rule_status)


@router.get("/rules/{family}/{code}/versions")
def list_rule_versions(
    family: str,
    code: str,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[dict]:
    return admin_rule_service.list_versions(db, family, code)


@router.post("/rules/{family}")
def create_rule(
    family: str,
    payload: dict,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    """新建规则版本（新 code 或既有 code 的下一版），落 draft 不影响引擎。"""
    return admin_rule_service.create_rule(db, user, family, payload)


@router.post("/rules/{family}/{row_id}/activate")
def activate_rule(
    family: str,
    row_id: int,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    """激活版本：同 code 旧 active 行自动 retired（引擎恒单 active）。"""
    return admin_rule_service.activate(db, user, family, row_id)


@router.post("/rules/{family}/{row_id}/retire")
def retire_rule(
    family: str,
    row_id: int,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    return admin_rule_service.retire(db, user, family, row_id)


@router.post("/rules/{family}/{row_id}/dry-run")
def dry_run_rule(
    family: str,
    row_id: int,
    case_id: int,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    """纯函数试算：对指定案例的当前输入/结论跑引擎，零 LLM 零落库。"""
    return admin_rule_service.dry_run(db, user, family, row_id, case_id)


_RULE_FAMILY_ENTITIES = {
    "state": ENTITY_STATE_RULE,
    "risk": ENTITY_RISK_RULE,
    "intervention": ENTITY_INTERVENTION_RULE,
}


@router.post("/rules/{family}/{code}/approve")
def approve_rule(
    family: str,
    code: str,
    payload: ApprovalIn,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    """规则转正：按 code 作用于当前 active 版本；凭证必填、单向不可逆。"""
    if family not in _RULE_FAMILY_ENTITIES:
        raise admin_rule_service._family_model(family)  # 统一 404
    return approval_service.approve(
        db, user, _RULE_FAMILY_ENTITIES[family], code,
        payload.evidence_ref, payload.note,
    )


# ---------------------------------------------------------------- 知识库管理（③）


@router.post("/knowledge/documents")
def import_knowledge_text(
    payload: KnowledgeImportIn,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    """粘贴文本导入：抽取（直接文本）→ 分块 → 嵌入 → 落库（active，上传即正式 is_demo=false）。"""
    meta = payload.model_dump(exclude={"text"})
    return admin_knowledge_service.import_document(
        db, user, meta, text=payload.text
    )


@router.post("/knowledge/documents/{doc_id}/retry-embed")
def retry_knowledge_embed(
    doc_id: int,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    """重试嵌入失败的文档（异步嵌入 0018；仅 embed_failed 态）。"""
    doc = db.get(KnowledgeDocument, doc_id)
    if doc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "not_found", "message": "文档不存在"},
        )
    return admin_knowledge_service.retry_embed(db, user, doc)


@router.post("/knowledge/preview-chunks")
def preview_knowledge_chunks(
    payload: KnowledgePreviewIn,
    user: User = Depends(require_admin),
) -> dict:
    """粘贴文本分块预览（导入页右栏）：与导入同口径校验与分块，零写入零嵌入。"""
    return admin_knowledge_service.preview_chunks(text=payload.text)


@router.post("/knowledge/preview-chunks-file")
async def preview_knowledge_chunks_file(
    file: UploadFile = File(...),
    user: User = Depends(require_admin),
) -> dict:
    """文件分块预览（txt / md / PDF 文本层；扫描件与导入同口径 422）。"""
    file_bytes = await file.read()
    return admin_knowledge_service.preview_chunks(
        file_bytes=file_bytes, filename=file.filename or ""
    )


@router.post("/knowledge/documents/import-file")
async def import_knowledge_file(
    file: UploadFile = File(...),
    title: str = Form(...),
    source_name: SourceName | None = Form(None),
    version: str = Form("1"),
    system: str | None = Form(None),
    doc_kind: DocKind = Form("literature"),
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    """文件导入（txt/md/PDF 文本层；扫描件无文本层如实 422 拒绝；doc_kind 非法 422）。"""
    file_bytes = await file.read()
    meta = {
        "title": title,
        "source_name": source_name,
        "version": version,
        "system": system,
        "doc_kind": doc_kind,
    }
    return admin_knowledge_service.import_document(
        db, user, meta, file_bytes=file_bytes, filename=file.filename or ""
    )


@router.get("/knowledge/documents")
def admin_list_knowledge(
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[dict]:
    """知识文档列表（admin）：附 needs_reembed = 向量空间 ≠ 当前 Provider
    （Knowledge-embedding 卡 B；配置无效时当前键未知，全部按需重嵌入标注）。"""
    from app.knowledge.search_service import list_documents

    try:
        current_key = get_embedding_provider().name
    except ValueError:
        current_key = None
    return [
        {**d.model_dump(), "needs_reembed": d.embedding_provider != current_key}
        for d in list_documents(db)
    ]


@router.get("/knowledge/documents/{doc_id}")
def admin_get_knowledge(
    doc_id: int,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    return admin_knowledge_service.get_document(db, doc_id)


@router.post("/knowledge/documents/{doc_id}/retire")
def retire_knowledge(
    doc_id: int,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    """软下线：检索即排除；文档与块保留（引用追溯）。"""
    return admin_knowledge_service.retire(db, user, doc_id)


@router.delete("/knowledge/documents/{doc_id}")
def delete_knowledge(
    doc_id: int,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    """物理删除（用户 2026-12-13 方案①）：无引用快照才允许；有引用 → 409。"""
    return admin_knowledge_service.delete_document(db, user, doc_id)


@router.post("/knowledge/re-embed")
def reembed_knowledge(
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    """全量重嵌入（Knowledge-embedding 卡 B）：向量空间 ≠ 当前 Provider 的文档逐篇
    原地翻新块向量（chunk 不变、引用不断链），逐文档事务；返回
    {embedding_provider, documents, chunks, failed[]}，单篇失败如实进失败清单。
    配置预检失败（如缺 EMBEDDING_API_KEY）→ 503 embedding_unavailable，未处理任何文档。"""
    try:
        return admin_knowledge_service.reembed_all(db, user)
    except RuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "code": "embedding_unavailable",
                "message": f"重嵌入未执行：{exc}",
            },
        ) from exc


@router.post("/knowledge/documents/{doc_id}/approve")
def approve_knowledge_retired(doc_id: int):
    """文档转正已退役（「管理员上传即正式」，D13 / D05 登记）：上传即 is_demo=false，
    存量演示文档由管理员软下线。require_admin 先行（医生 403）；服务层
    approval_service 文档分支代码保留不调用（关闸不拆）。响应体不入参——410 不受请求体影响。"""
    raise HTTPException(
        status_code=status.HTTP_410_GONE,
        detail={
            "code": "gone",
            "message": "文档转正端点已退役：「管理员上传即正式」（D13 / D05 登记），"
            "上传即 is_demo=false；存量演示文档请软下线",
        },
    )


# ---------------------------------------------------------------- Prompt 转正退役（③）


@router.post("/prompts/{key}/approve")
def approve_prompt_retired(key: str):
    """Prompt 转正已退役（Prompt 纳入「上传即正式」，用户 2026-12-01 拍板）：新建版本
    一律正式；历史版本演示标注如实保留。服务层 Prompt 分支代码保留不调用。"""
    raise HTTPException(
        status_code=status.HTTP_410_GONE,
        detail={
            "code": "gone",
            "message": "Prompt 转正端点已退役：新建版本一律正式（is_demo=false，"
            "D13 登记）；历史版本的演示标注如实保留",
        },
    )
