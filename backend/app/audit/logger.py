"""业务层审计写入。G1 覆盖：登录(成功/失败)、查看敏感数据、创建客户/案例。"""
from typing import Any

from fastapi import Request
from sqlalchemy.orm import Session

from app.models.audit_log import AuditLog

# PRD 16 章：审计事件至少含 login / view_sensitive_data 等；G1 先落地其中一部分
EVENT_LOGIN = "login"
EVENT_LOGIN_FAILURE = "login_failure"
EVENT_VIEW_SENSITIVE_DATA = "view_sensitive_data"
EVENT_CUSTOMER_CREATED = "customer_created"
EVENT_CASE_CREATED = "case_created"
EVENT_FILE_UPLOADED = "file_uploaded"
EVENT_FILE_VIEWED = "file_viewed"
EVENT_OCR_INDICATOR_EDITED = "ocr_indicator_edited"
EVENT_OCR_INDICATOR_DELETED = "ocr_indicator_deleted"
EVENT_OCR_INDICATOR_BATCH_REVIEWED = "ocr_indicator_batch_reviewed"
EVENT_OCR_TASK_DELETED = "ocr_task_deleted"
EVENT_OCR_TASK_CANCELLED = "ocr_task_cancelled"
EVENT_OCR_CONFIRMED = "ocr_confirmed"
EVENT_OCR_TASK_RETRIED = "ocr_task_retried"
EVENT_OCR_TASK_SELECTION_CHANGED = "ocr_task_selection_changed"
EVENT_STATE_CALCULATED = "state_calculated"
EVENT_STATE_DOCTOR_OVERRIDE = "state_doctor_override"
EVENT_KNOWLEDGE_SEARCHED = "knowledge_searched"
EVENT_KNOWLEDGE_DOCUMENTS_LISTED = "knowledge_documents_listed"
EVENT_AI_ANALYSIS_STARTED = "ai_analysis_started"
EVENT_AI_ANALYSIS_SUCCEEDED = "ai_analysis_succeeded"
EVENT_AI_ANALYSIS_FAILED = "ai_analysis_failed"
EVENT_AI_ANALYSIS_CANCELLED = "ai_analysis_cancelled"
EVENT_AI_ANALYSIS_RETRIED = "ai_analysis_retried"
EVENT_AI_DOCTOR_REVIEWED = "ai_doctor_reviewed"
EVENT_RISK_CALCULATED = "risk_calculated"
EVENT_RISK_DOCTOR_REVIEWED = "risk_doctor_reviewed"
EVENT_INTERVENTION_CALCULATED = "intervention_calculated"
EVENT_INTERVENTION_DOCTOR_REVIEWED = "intervention_doctor_reviewed"
EVENT_INDICATOR_DOCTOR_MARKED = "indicator_doctor_marked"
# G10 报告发布（PRD 16：审计事件至少含发布、导出）
EVENT_REPORT_GENERATED = "report_generated"
EVENT_REPORT_PUBLISHED = "report_published"
EVENT_REPORT_PDF_EXPORTED = "report_pdf_exported"
EVENT_REPORT_H5_LINK_REGENERATED = "report_h5_link_regenerated"
# Admin-console 管理台（Prompt 模板；规则/知识/转正事件随 ②③ 节补充）
EVENT_PROMPT_VERSION_CREATED = "prompt_version_created"
EVENT_PROMPT_ACTIVATED = "prompt_activated"
EVENT_PROMPT_VERSION_DELETED = "prompt_version_deleted"
EVENT_PROMPT_DRY_RUN = "prompt_dry_run"
# Admin-console 规则管理（state/risk/intervention 三类共用）
EVENT_RULE_CREATED = "rule_created"
EVENT_RULE_ACTIVATED = "rule_activated"
EVENT_RULE_RETIRED = "rule_retired"
EVENT_RULE_DRY_RUN = "rule_dry_run"
# Admin-console 知识导入与转正台账（③）
EVENT_KNOWLEDGE_IMPORTED = "knowledge_imported"
EVENT_KNOWLEDGE_RETIRED = "knowledge_retired"
EVENT_KNOWLEDGE_DELETED = "knowledge_deleted"
EVENT_KNOWLEDGE_APPROVED = "knowledge_approved"
# Knowledge-embedding 卡 B：全量重嵌入（挂全库事件，meta 含 Provider 名与计数）
EVENT_KNOWLEDGE_REEMBEDDED = "knowledge_reembedded"
# Admin-runtime-ai-settings：管理台改依据模式 / top-k / 检索阈值
EVENT_RUNTIME_AI_SETTINGS_CHANGED = "runtime_ai_settings_changed"
EVENT_RUNTIME_AI_SETTINGS_RESET = "runtime_ai_settings_reset"
EVENT_RULE_APPROVED = "rule_approved"
EVENT_PROMPT_APPROVED = "prompt_approved"


def _client_ip(request: Request | None) -> str | None:
    if request is None or request.client is None:
        return None
    return request.client.host


def record(
    db: Session,
    event_type: str,
    user_id: int | None = None,
    entity_type: str | None = None,
    entity_id: str | int | None = None,
    meta: dict[str, Any] | None = None,
    request: Request | None = None,
) -> None:
    db.add(
        AuditLog(
            event_type=event_type,
            user_id=user_id,
            entity_type=entity_type,
            entity_id=str(entity_id) if entity_id is not None else None,
            ip=_client_ip(request),
            meta=meta,
        )
    )
    db.commit()
