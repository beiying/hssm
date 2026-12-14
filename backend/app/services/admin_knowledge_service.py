"""Admin-console 知识导入服务（③）：抽取 → 全文 → 分块 → 嵌入 → 落库。

支持粘贴文本 / txt / md / PDF 文本层（pypdfium2 直抽；无文本层扫描件如实
422 拒绝，不做 OCR 推测）；导入即 status=active、is_demo=false（管理员
上传即正式，D05 已关闭）；停用为软下线（检索排除）。
物理删除（用户 2026-12-13 拍板方案①）：仅当无任何分析引用快照时允许，
有引用则 409，避免打断追溯。分块：按段落聚合，目标 ~400 字/块、上限 600。
"""
import re

import pypdfium2 as pdfium
import sqlalchemy as sa
from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.ai.corpus import RULE_DOC_KINDS
from app.audit import logger as audit
from app.core.config import get_settings
from app.knowledge.provider import EmbeddingProvider, get_embedding_provider
from app.models.intervention_result import InterventionResult
from app.models.knowledge_chunk import KnowledgeChunk
from app.models.knowledge_citation import KnowledgeCitation
from app.models.knowledge_document import KnowledgeDocument
from app.models.risk_citation import RiskCitation
from app.models.state_citation import StateCitation
from app.models.user import User

CHUNK_MIN = 300  # 达到下限后遇到下一段即断块（目标区间 300~600 字/块）
CHUNK_TARGET = 400
CHUNK_MAX = 600
MIN_TEXT_CHARS = 50
MAX_TEXT_CHARS = 1_000_000  # 异步嵌入（0018）后时长不再是约束，30 万 → 100 万


def _validation_error(message: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        detail={"code": "validation_error", "message": message},
    )


def _not_found(message: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail={"code": "not_found", "message": message},
    )


def _conflict(message: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail={"code": "conflict", "message": message},
    )


# ---------------------------------------------------------------- 抽取与分块


def chunk_text(text: str) -> list[str]:
    """段落聚合分块：缓冲达到 CHUNK_MIN 后遇下一段即断块；上限 CHUNK_MAX；超长段硬切。"""
    paragraphs = [p.strip() for p in re.split(r"\n+", text) if p.strip()]
    chunks: list[str] = []
    buf = ""
    for para in paragraphs:
        if len(para) > CHUNK_MAX:
            if buf:
                chunks.append(buf)
                buf = ""
            for i in range(0, len(para), CHUNK_TARGET):
                chunks.append(para[i : i + CHUNK_TARGET])
            continue
        if buf and (len(buf) >= CHUNK_MIN or len(buf) + len(para) + 1 > CHUNK_MAX):
            chunks.append(buf)
            buf = para
        else:
            buf = f"{buf}\n{para}" if buf else para
    if buf:
        chunks.append(buf)
    return chunks


def _extract_pdf_pages(file_bytes: bytes) -> list[tuple[int, str]]:
    try:
        pdf = pdfium.PdfDocument(file_bytes)
    except Exception as exc:  # noqa: BLE001  pypdfium2 各类损坏文件异常
        raise _validation_error(f"PDF 解析失败：{exc}") from exc
    pages: list[tuple[int, str]] = []
    for i in range(len(pdf)):
        try:
            text = pdf[i].get_textpage().get_text_range()
        except Exception as exc:  # noqa: BLE001
            raise _validation_error(f"PDF 第 {i + 1} 页文本抽取失败：{exc}") from exc
        pages.append((i + 1, text or ""))
    return pages


def _extract(
    file_bytes: bytes | None, filename: str, text: str | None
) -> tuple[str, list[tuple[int, str]] | None]:
    """返回 (全文, 分页信息)。分页信息仅 PDF 提供（chunk 记录页码）。"""
    if file_bytes is None:
        return text or "", None
    lowered = filename.lower()
    if lowered.endswith(".pdf"):
        pages = _extract_pdf_pages(file_bytes)
        full = "\n\n".join(page_text for _, page_text in pages)
        return full, pages
    # txt / md：UTF-8 直读
    try:
        decoded = file_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise _validation_error("文本文件须为 UTF-8 编码") from exc
    return decoded, None


# ---------------------------------------------------------------- 导入


def preview_chunks(
    text: str | None = None,
    file_bytes: bytes | None = None,
    filename: str = "",
) -> dict:
    """分块预览（导入页右栏数据源）：与导入完全同口径的抽取 / 校验 / 分块，
    零写入、零嵌入、不审计——导入前所见即所得。"""
    full_text, pdf_pages = _extract(file_bytes, filename, text)
    stripped = full_text.strip()
    if len(stripped) < MIN_TEXT_CHARS:
        raise _validation_error(
            f"抽取文本过短（{len(stripped)} 字符 < {MIN_TEXT_CHARS}）："
            "扫描件 PDF 无文本层，请提供文本层 PDF 或直接粘贴文本（不做 OCR 推测）"
        )
    if len(stripped) > MAX_TEXT_CHARS:
        raise _validation_error(f"文本超过上限（{MAX_TEXT_CHARS} 字符），请分篇导入")
    if pdf_pages is not None:
        blocks: list[tuple[int, str]] = []
        for page_no, page_text in pdf_pages:
            blocks.extend((page_no, c) for c in chunk_text(page_text))
    else:
        blocks = [(1, c) for c in chunk_text(full_text)]
    return {
        "chars": len(stripped),
        "chunk_count": len(blocks),
        "chunks": [
            {
                "seq": seq,
                "page": page_no,
                "section": content.split("\n", 1)[0][:100],
                "content": content,
            }
            for seq, (page_no, content) in enumerate(blocks, start=1)
        ],
    }


def import_document(
    db: Session,
    user: User,
    meta: dict,
    text: str | None = None,
    file_bytes: bytes | None = None,
    filename: str = "",
) -> dict:
    full_text, pdf_pages = _extract(file_bytes, filename, text)
    stripped = full_text.strip()
    if len(stripped) < MIN_TEXT_CHARS:
        raise _validation_error(
            f"抽取文本过短（{len(stripped)} 字符 < {MIN_TEXT_CHARS}）："
            "扫描件 PDF 无文本层，请提供文本层 PDF 或直接粘贴文本（不做 OCR 推测）"
        )
    if len(stripped) > MAX_TEXT_CHARS:
        raise _validation_error(f"文本超过上限（{MAX_TEXT_CHARS} 字符），请分篇导入")

    # 分块（PDF 按页分块并记录页码；纯文本页码恒 1）
    if pdf_pages is not None:
        blocks: list[tuple[int, str]] = []
        for page_no, page_text in pdf_pages:
            blocks.extend((page_no, c) for c in chunk_text(page_text))
    else:
        blocks = [(1, c) for c in chunk_text(full_text)]
    if not blocks:  # 理论不可达（长度校验在前）；防御性兜底
        raise _validation_error("未产生任何内容块")

    provider = get_embedding_provider()
    doc = KnowledgeDocument(
        title=meta["title"],
        source_name=meta.get("source_name") or "",  # 非必填闭集（2026-12-12），省略落空串
        version=meta.get("version") or "1",
        system=meta.get("system") or None,
        # 文档类型（Knowledge-evidence-mode）：文献（默认）/ 规则型三子类；值域校验在 Schema 层
        doc_kind=meta.get("doc_kind") or "literature",
        # 异步嵌入（0018）：先以 embedding 态落库（检索只认 active，天然不可召回），
        # worker 回填向量后转 active；失败转 embed_failed（可重试）
        status="embedding",
        # 管理员上传即正式（D13 / D05 登记，用户 2026-11-29 拍板）：正式化授权由
        # 管理员上传承担（source_name 上传采集），凭证转正对文档退役
        is_demo=False,
        content=full_text,
        embedding_provider=provider.name,
    )
    db.add(doc)
    db.flush()

    # 块随文档同步落库（embedding=NULL，页码/章节在此保留）；抽取失败整篇回滚
    for seq, (page_no, content) in enumerate(blocks, start=1):
        db.add(
            KnowledgeChunk(
                document_id=doc.id,
                seq=seq,
                content=content,
                section=content.split("\n", 1)[0][:100],
                page=page_no,
                embedding=None,
            )
        )
    db.commit()
    db.refresh(doc)
    dispatch_embed(db, doc)
    return _doc_out(db, doc, chunk_count=len(blocks))


# ---------------------------------------------------------------- 异步嵌入（0018）


def _enqueue_embed(doc_id: int) -> None:
    """queue 模式派发（测试可替换的接缝）；worker 见 app/workers/knowledge.py。"""
    from app.workers.knowledge import run_knowledge_embed

    run_knowledge_embed.send(doc_id)


def dispatch_embed(db: Session, doc: KnowledgeDocument) -> None:
    """inline=请求内同步嵌入（测试/无 worker）；queue=Dramatiq 异步。"""
    if get_settings().knowledge_worker_mode == "inline":
        embed_document(db, doc)
        return
    _enqueue_embed(doc.id)


def embed_document(db: Session, doc: KnowledgeDocument) -> None:
    """回填向量并转 active；失败转 embed_failed（留因可重试），不吞异常场景：
    调用方（worker/inline）依赖状态落库判断结果。幂等：非 embedding 态直接返回。"""
    if doc.status != "embedding":
        return
    chunk_rows = db.scalars(
        sa.select(KnowledgeChunk)
        .where(KnowledgeChunk.document_id == doc.id)
        .order_by(KnowledgeChunk.seq)
    ).all()
    try:
        provider = get_embedding_provider()
        doc.embedding_provider = provider.name
        vectors = provider.embed_texts([c.content for c in chunk_rows])
        if len(vectors) != len(chunk_rows):
            raise RuntimeError(
                f"embedding 返回数量不符（期望 {len(chunk_rows)}，实得 {len(vectors)}）"
            )
        for chunk, vector in zip(chunk_rows, vectors, strict=True):
            chunk.embedding = vector
        doc.status = "active"
        doc.embed_error = None
        db.commit()
    except Exception as exc:  # noqa: BLE001  失败如实落态留因，供管理台重试
        db.rollback()
        doc = db.get(KnowledgeDocument, doc.id)
        doc.status = "embed_failed"
        doc.embed_error = str(exc)[:500]
        db.commit()
        audit.record(
            db,
            event_type="knowledge_embed_failed",
            entity_type="knowledge_document",
            entity_id=doc.id,
            meta={"error": doc.embed_error},
        )
        return
    audit.record(
        db,
        event_type=audit.EVENT_KNOWLEDGE_IMPORTED,
        entity_type="knowledge_document",
        entity_id=doc.id,
        meta={
            "title": doc.title,
            "chunk_count": len(chunk_rows),
            "embedding_provider": doc.embedding_provider,
        },
    )


def retry_embed(db: Session, user: User, doc: KnowledgeDocument) -> dict:
    """仅 embed_failed 可重试：重置 embedding 态并重新派发。"""
    if doc.status != "embed_failed":
        raise _validation_error("仅嵌入失败的文档可以重试")
    doc.status = "embedding"
    doc.embed_error = None
    db.commit()
    db.refresh(doc)
    dispatch_embed(db, doc)
    return _doc_out(db, doc)


# ---------------------------------------------------------------- 查询与下线


def _doc_out(db: Session, doc: KnowledgeDocument, chunk_count: int | None = None) -> dict:
    if chunk_count is None:
        chunk_count = len(
            db.scalars(
                sa.select(KnowledgeChunk).where(KnowledgeChunk.document_id == doc.id)
            ).all()
        )
    return {
        "id": doc.id,
        "title": doc.title,
        "source_name": doc.source_name,
        "version": doc.version,
        "system": doc.system,
        "doc_kind": doc.doc_kind,
        "status": doc.status,
        "is_demo": doc.is_demo,
        "embedding_provider": doc.embedding_provider,
        "embed_error": doc.embed_error,
        "chunk_count": chunk_count,
        "created_at": doc.created_at,
    }


def rule_doc_counts(db: Session) -> dict[str, int]:
    """active 规则型文档按子类计数（admin ai-config「规则型 N 篇」展示）。"""
    rows = db.execute(
        sa.select(KnowledgeDocument.doc_kind, sa.func.count())
        .where(
            KnowledgeDocument.status == "active",
            KnowledgeDocument.doc_kind.in_(RULE_DOC_KINDS),
        )
        .group_by(KnowledgeDocument.doc_kind)
    ).all()
    counts = dict.fromkeys(RULE_DOC_KINDS, 0)
    counts.update({kind: n for kind, n in rows})
    return counts


def get_document(db: Session, doc_id: int) -> dict:
    doc = db.get(KnowledgeDocument, doc_id)
    if doc is None:
        raise _not_found(f"知识文档 {doc_id} 不存在")
    chunks = db.scalars(
        sa.select(KnowledgeChunk)
        .where(KnowledgeChunk.document_id == doc_id)
        .order_by(KnowledgeChunk.seq)
    ).all()
    return {
        **_doc_out(db, doc, chunk_count=len(chunks)),
        "content": doc.content,
        "chunks": [
            {
                "seq": c.seq,
                "section": c.section,
                "page": c.page,
                "content": c.content,
            }
            for c in chunks
        ],
    }


def retire(db: Session, user: User, doc_id: int) -> dict:
    doc = db.get(KnowledgeDocument, doc_id)
    if doc is None:
        raise _not_found(f"知识文档 {doc_id} 不存在")
    doc.status = "retired"
    db.commit()
    db.refresh(doc)
    audit.record(
        db,
        event_type=audit.EVENT_KNOWLEDGE_RETIRED,
        user_id=user.id,
        entity_type="knowledge_document",
        entity_id=doc.id,
        meta={"title": doc.title},
    )
    return _doc_out(db, doc)


def citation_refcount(db: Session, doc_id: int) -> dict[str, int]:
    """各通道引用快照条数（知识 / 状态 / 风险表 + 干预 JSON）。"""
    knowledge = (
        db.scalar(
            sa.select(sa.func.count())
            .select_from(KnowledgeCitation)
            .where(KnowledgeCitation.document_id == doc_id)
        )
        or 0
    )
    state = (
        db.scalar(
            sa.select(sa.func.count())
            .select_from(StateCitation)
            .where(StateCitation.document_id == doc_id)
        )
        or 0
    )
    risk = (
        db.scalar(
            sa.select(sa.func.count())
            .select_from(RiskCitation)
            .where(RiskCitation.document_id == doc_id)
        )
        or 0
    )
    intervention = 0
    for row in db.scalars(
        sa.select(InterventionResult).where(InterventionResult.citations.is_not(None))
    ).all():
        for cite in row.citations or []:
            if isinstance(cite, dict) and cite.get("document_id") == doc_id:
                intervention += 1
    return {
        "knowledge": int(knowledge),
        "state": int(state),
        "risk": int(risk),
        "intervention": int(intervention),
    }


def delete_document(db: Session, user: User, doc_id: int) -> dict:
    """物理删除文档与分块；任一通道有引用快照 → 409（追溯优先）。"""
    doc = db.get(KnowledgeDocument, doc_id)
    if doc is None:
        raise _not_found(f"知识文档 {doc_id} 不存在")

    refs = citation_refcount(db, doc_id)
    total = sum(refs.values())
    if total > 0:
        raise _conflict(
            "文档已被分析引用（"
            f"知识 {refs['knowledge']} / 状态 {refs['state']} / "
            f"风险 {refs['risk']} / 干预 {refs['intervention']}），"
            "为保留追溯不可删除；可先「停用」使其退出检索"
        )

    title = doc.title
    chunk_count = (
        db.scalar(
            sa.select(sa.func.count())
            .select_from(KnowledgeChunk)
            .where(KnowledgeChunk.document_id == doc_id)
        )
        or 0
    )
    db.execute(sa.delete(KnowledgeChunk).where(KnowledgeChunk.document_id == doc_id))
    db.delete(doc)
    db.commit()
    audit.record(
        db,
        event_type=audit.EVENT_KNOWLEDGE_DELETED,
        user_id=user.id,
        entity_type="knowledge_document",
        entity_id=doc_id,
        meta={"title": title, "chunk_count": int(chunk_count)},
    )
    return {"id": doc_id, "title": title, "deleted": True, "chunk_count": int(chunk_count)}


# ---------------------------------------------------------------- 全量重嵌入（Knowledge-embedding 卡 B）


def pending_reembed_count(db: Session, provider_key: str | None = None) -> int:
    """向量空间与当前 Provider 不一致的文档数（含已下线：再上线时不应是陈旧向量）。"""
    key = provider_key or get_embedding_provider().name
    return (
        db.scalar(
            sa.select(sa.func.count())
            .select_from(KnowledgeDocument)
            .where(KnowledgeDocument.embedding_provider != key)
        )
        or 0
    )


def reembed_all(
    db: Session,
    user: User,
    provider: EmbeddingProvider | None = None,
) -> dict:
    """全量重嵌入：embedding_provider != 当前 Provider 的文档逐篇翻新。

    - **原地更新块向量**（不重分块）：chunk id / seq / section / page 不变，
      历史引用（knowledge_citations.chunk_id）不断链；
    - 不限 status（已下线文档再上线时不应是陈旧向量）；
    - 逐文档事务：单篇失败回滚该篇、其余继续，失败清单如实返回；
    - 全程一个 Provider，不回落；审计挂全库事件，meta 含 Provider 名与计数。
    """
    provider = provider or get_embedding_provider()
    documents = chunks_done = 0
    failed: list[dict] = []
    doc_ids = db.scalars(
        sa.select(KnowledgeDocument.id)
        .where(
            KnowledgeDocument.embedding_provider != provider.name,
            # 异步嵌入（0018）：嵌入中的文档不参与全量重嵌入（防并发写）
            KnowledgeDocument.status != "embedding",
        )
        .order_by(KnowledgeDocument.id)
    ).all()
    if doc_ids:
        # 配置预检（Provider 约定：空列表不调用外部接口但校验配置）：缺密钥等配置
        # 错误直接抛出，不伪装成「每篇都失败」
        provider.embed_texts([])
    for doc_id in doc_ids:
        doc = db.get(KnowledgeDocument, doc_id)
        chunk_rows = db.scalars(
            sa.select(KnowledgeChunk)
            .where(KnowledgeChunk.document_id == doc_id)
            .order_by(KnowledgeChunk.seq)
        ).all()
        try:
            if not chunk_rows:
                raise RuntimeError("文档无内容块，无法重嵌入")
            vectors = provider.embed_texts([c.content for c in chunk_rows])
            if len(vectors) != len(chunk_rows):
                raise RuntimeError(
                    f"embedding 返回数量不符（期望 {len(chunk_rows)}，实得 {len(vectors)}）"
                )
            for chunk, vector in zip(chunk_rows, vectors, strict=True):
                chunk.embedding = vector
            doc.embedding_provider = provider.name
            db.commit()
            documents += 1
            chunks_done += len(chunk_rows)
        except Exception as exc:  # noqa: BLE001  单篇失败如实登记，不中断其余文档
            db.rollback()
            failed.append(
                {
                    "document_id": doc_id,
                    "title": doc.title,
                    "error": " ".join(str(exc).split())[:300],
                }
            )
    audit.record(
        db,
        event_type=audit.EVENT_KNOWLEDGE_REEMBEDDED,
        user_id=user.id,
        entity_type="knowledge_document",
        meta={
            "embedding_provider": provider.name,
            "documents": documents,
            "chunks": chunks_done,
            "failed": len(failed),
        },
    )
    return {
        "embedding_provider": provider.name,
        "documents": documents,
        "chunks": chunks_done,
        "failed": failed,
    }
