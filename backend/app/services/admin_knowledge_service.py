"""Admin-console 知识导入服务（③）：抽取 → 全文 → 分块 → 嵌入 → 落库。

支持粘贴文本 / txt / md / PDF 文本层（pypdfium2 直抽；无文本层扫描件如实
422 拒绝，不做 OCR 推测）；导入即 status=active、is_demo=true（D05 转正前
检索引用仍演示态，AI 任务 OR 规则自动生效）；停用为软下线（检索排除，
不硬删——引用追溯红线）。分块：按段落聚合，目标 ~400 字/块、上限 600。
"""
import re

import pypdfium2 as pdfium
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit import logger as audit
from app.knowledge.provider import get_embedding_provider
from app.models.knowledge_chunk import KnowledgeChunk
from app.models.knowledge_document import KnowledgeDocument
from app.models.user import User

CHUNK_MIN = 300  # 达到下限后遇到下一段即断块（目标区间 300~600 字/块）
CHUNK_TARGET = 400
CHUNK_MAX = 600
MIN_TEXT_CHARS = 50
MAX_TEXT_CHARS = 100_000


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

    doc = KnowledgeDocument(
        title=meta["title"],
        source_type=meta.get("source_type") or "manual",
        source_name=meta["source_name"],
        version=meta.get("version") or "1",
        system=meta.get("system") or None,
        evidence_level=meta["evidence_level"],
        status="active",
        is_demo=True,
        content=full_text,
    )
    db.add(doc)
    db.flush()

    provider = get_embedding_provider()
    embeddings = provider.embed_texts([content for _, content in blocks])
    for seq, ((page_no, content), vector) in enumerate(zip(blocks, embeddings), start=1):
        db.add(
            KnowledgeChunk(
                document_id=doc.id,
                seq=seq,
                content=content,
                section=content.split("\n", 1)[0][:100],
                page=page_no,
                embedding=vector,
            )
        )
    db.commit()
    db.refresh(doc)
    audit.record(
        db,
        event_type=audit.EVENT_KNOWLEDGE_IMPORTED,
        user_id=user.id,
        entity_type="knowledge_document",
        entity_id=doc.id,
        meta={"title": doc.title, "chunk_count": len(blocks), "chars": len(stripped)},
    )
    return _doc_out(db, doc, chunk_count=len(blocks))


# ---------------------------------------------------------------- 查询与下线


def _doc_out(db: Session, doc: KnowledgeDocument, chunk_count: int | None = None) -> dict:
    if chunk_count is None:
        chunk_count = len(
            db.scalars(
                select(KnowledgeChunk).where(KnowledgeChunk.document_id == doc.id)
            ).all()
        )
    return {
        "id": doc.id,
        "title": doc.title,
        "source_type": doc.source_type,
        "source_name": doc.source_name,
        "version": doc.version,
        "system": doc.system,
        "evidence_level": doc.evidence_level,
        "status": doc.status,
        "is_demo": doc.is_demo,
        "chunk_count": chunk_count,
        "created_at": doc.created_at,
    }


def get_document(db: Session, doc_id: int) -> dict:
    doc = db.get(KnowledgeDocument, doc_id)
    if doc is None:
        raise _not_found(f"知识文档 {doc_id} 不存在")
    chunks = db.scalars(
        select(KnowledgeChunk)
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
