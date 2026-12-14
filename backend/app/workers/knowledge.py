"""知识嵌入任务 actor：由 Dramatiq worker 进程消费（queue 模式）。

异步嵌入（迁移 0018）：导入请求同步落库 embedding 态后派发本任务，
回填向量并转 active；失败转 embed_failed（留因，管理台可重试）。
max_retries=0 沿 OCR 先例——失败态落库 + 人工重试链路。
"""
import dramatiq

from app.db.base import SessionLocal
from app.models.knowledge_document import KnowledgeDocument
from app.services.admin_knowledge_service import embed_document


@dramatiq.actor(max_retries=0)
def run_knowledge_embed(doc_id: int) -> None:
    with SessionLocal() as db:
        doc = db.get(KnowledgeDocument, doc_id)
        if doc is None or doc.status != "embedding":
            return  # 已取消/重复投递/状态已变：不执行
        embed_document(db, doc)
