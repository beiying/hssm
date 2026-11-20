"""转正台账服务（③）：演示态→正式态的唯一出口。

D14 登记：evidence_ref 必填（对应 D04/D05/D06 等审批凭证号）、单向不可逆
（正式态重复转正 409，正式→演示无路径）；同一事务内翻实体 is_demo +
写 approval_records 台账 + 审计事件。规则按 code 作用于当前 active 版本；
知识文档按 id；Prompt 按 key 作用于当前 active 版本。
"""
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit import logger as audit
from app.models.approval_record import (
    ENTITY_INTERVENTION_RULE,
    ENTITY_KNOWLEDGE_DOCUMENT,
    ENTITY_PROMPT_TEMPLATE,
    ENTITY_RISK_RULE,
    ENTITY_STATE_RULE,
    ApprovalRecord,
)
from app.models.intervention_rule import InterventionRule
from app.models.knowledge_document import KnowledgeDocument
from app.models.prompt_template import KEY_SYSTEM, KEY_USER, PromptTemplate
from app.models.risk_rule import RiskRule
from app.models.state_rule import StateRule
from app.models.user import User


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


def _approve_event(entity_type: str) -> str:
    return {
        ENTITY_STATE_RULE: audit.EVENT_RULE_APPROVED,
        ENTITY_RISK_RULE: audit.EVENT_RULE_APPROVED,
        ENTITY_INTERVENTION_RULE: audit.EVENT_RULE_APPROVED,
        ENTITY_KNOWLEDGE_DOCUMENT: audit.EVENT_KNOWLEDGE_APPROVED,
        ENTITY_PROMPT_TEMPLATE: audit.EVENT_PROMPT_APPROVED,
    }[entity_type]


def _resolve(db: Session, entity_type: str, entity_code: str) -> Any:
    """entity_code → 当前要转正的行（规则/Prompt 取 active 版本）。"""
    if entity_type in (
        ENTITY_STATE_RULE,
        ENTITY_RISK_RULE,
        ENTITY_INTERVENTION_RULE,
    ):
        model = {
            ENTITY_STATE_RULE: StateRule,
            ENTITY_RISK_RULE: RiskRule,
            ENTITY_INTERVENTION_RULE: InterventionRule,
        }[entity_type]
        return db.scalar(
            select(model)
            .where(model.code == entity_code, model.status == "active")
            .order_by(model.id.desc())
            .limit(1)
        )
    if entity_type == ENTITY_KNOWLEDGE_DOCUMENT:
        try:
            doc_id = int(entity_code)
        except ValueError as exc:
            raise _validation_error("知识文档标识须为数字 id") from exc
        return db.get(KnowledgeDocument, doc_id)
    if entity_type == ENTITY_PROMPT_TEMPLATE:
        if entity_code not in (KEY_SYSTEM, KEY_USER):
            return None
        return db.scalar(
            select(PromptTemplate).where(
                PromptTemplate.key == entity_code,
                PromptTemplate.status == "active",
            )
        )
    return None


def approve(
    db: Session,
    user: User,
    entity_type: str,
    entity_code: str,
    evidence_ref: str | None,
    note: str | None = None,
) -> dict:
    evidence = (evidence_ref or "").strip()
    if not evidence:
        raise _validation_error("转正必须提供审批凭证号（evidence_ref，对应 D 系列交付）")
    row = _resolve(db, entity_type, entity_code)
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "not_found", "message": f"未找到可转正的 {entity_type}：{entity_code}"},
        )
    if not row.is_demo:
        raise _conflict(f"{entity_code} 已是正式态（转正单向不可逆，无回退路径）")

    row.is_demo = False
    db.add(
        ApprovalRecord(
            entity_type=entity_type,
            entity_code=str(entity_code),
            entity_version=str(getattr(row, "version", "") or ""),
            evidence_ref=evidence[:200],
            note=(note or None),
            created_by=user.id,
        )
    )
    # audit.record 内部 commit：is_demo 翻转 + 台账 + 审计同一事务落库
    audit.record(
        db,
        event_type=_approve_event(entity_type),
        user_id=user.id,
        entity_type=entity_type,
        entity_id=row.id,
        meta={"entity_code": str(entity_code), "evidence_ref": evidence},
    )
    db.refresh(row)
    return {
        "entity_type": entity_type,
        "entity_code": str(entity_code),
        "entity_version": str(getattr(row, "version", "") or ""),
        "id": row.id,
        "is_demo": row.is_demo,
        "evidence_ref": evidence,
    }
