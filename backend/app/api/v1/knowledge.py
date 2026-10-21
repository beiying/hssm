"""知识库 API（G5）：证据素材检索 + 文档列表。

知识库为全局医学知识，登录即可访问（不做 owner 隔离），但所有访问写审计。
检索仅返回证据素材（无任何医学结论/建议字段）；LLM 解释归 G6。
"""
from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.audit import logger as audit
from app.db.base import get_db
from app.knowledge import search_service
from app.knowledge.provider import get_embedding_provider
from app.models.user import User
from app.schemas.knowledge import (
    KnowledgeDocumentOut,
    KnowledgeSearchIn,
    KnowledgeSearchOut,
)

router = APIRouter(prefix="/knowledge", tags=["knowledge"])


@router.post("/search", response_model=KnowledgeSearchOut)
def search_knowledge(
    payload: KnowledgeSearchIn,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> KnowledgeSearchOut:
    """证据素材检索：top-k 相似 chunk（含来源元数据与 is_demo 标注）。

    同一查询结果确定一致（本地演示嵌入）；无匹配返回空列表不伪造。
    """
    results = search_service.search_chunks(
        db, payload.query, payload.top_k, payload.system
    )
    audit.record(
        db,
        event_type=audit.EVENT_KNOWLEDGE_SEARCHED,
        user_id=current_user.id,
        entity_type="knowledge_search",
        meta={
            "query": payload.query,
            "top_k": payload.top_k,
            "system": payload.system,
            "result_count": len(results),
        },
        request=request,
    )
    return KnowledgeSearchOut(
        query=payload.query,
        top_k=payload.top_k,
        system=payload.system,
        embedding_provider=get_embedding_provider().name,
        results=results,
    )


@router.get("/documents", response_model=list[KnowledgeDocumentOut])
def list_knowledge_documents(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[KnowledgeDocumentOut]:
    """知识文档列表：演示文档 is_demo=true 全标，供核查演示数据边界。"""
    documents = search_service.list_documents(db)
    audit.record(
        db,
        event_type=audit.EVENT_KNOWLEDGE_DOCUMENTS_LISTED,
        user_id=current_user.id,
        entity_type="knowledge_document",
        meta={"count": len(documents)},
        request=request,
    )
    return documents
