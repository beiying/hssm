"""报告文件：校验、落存储、落库、发起 OCR 任务。"""
import hashlib
import uuid
from pathlib import PurePosixPath

from fastapi import HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.analysis_case import AnalysisCase
from app.models.report_file import ReportFile
from app.models.user import User
from app.services import case_service, ocr_task_service
from app.storage import get_storage

ALLOWED_EXT_MIME: dict[str, set[str]] = {
    ".pdf": {"application/pdf"},
    ".jpg": {"image/jpeg"},
    ".jpeg": {"image/jpeg"},
    ".png": {"image/png"},
    ".xlsx": {
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "application/octet-stream",  # 部分客户端上传 xlsx 的默认类型
    },
}


def _ext_of(filename: str) -> str:
    return PurePosixPath(filename).suffix.lower()


def validate_upload(filename: str, mime: str, size: int) -> None:
    ext = _ext_of(filename)
    allowed = ALLOWED_EXT_MIME.get(ext)
    if allowed is None or mime not in allowed:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={"code": "validation_error", "message": "不支持的文件类型（仅 PDF/JPG/PNG/XLSX）"},
        )
    limit = get_settings().max_upload_mb * 1024 * 1024
    if size <= 0 or size > limit:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={
                "code": "validation_error",
                "message": f"文件大小需在 1B ~ {get_settings().max_upload_mb}MB 之间",
            },
        )


def _validate_pdf_pages(content: bytes, filename: str) -> None:
    """PDF 页数上限（OCR_MAX_PAGES）：超出 422 提示拆分。

    页数读取失败（损坏文件）不在上传侧拦截——留待解析阶段转 failed 走重试。
    """
    if _ext_of(filename) != ".pdf":
        return
    from app.ocr.pdf_reader import count_pdf_pages

    try:
        pages = count_pdf_pages(content)
    except Exception:
        return
    max_pages = get_settings().ocr_max_pages
    if pages > max_pages:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={
                "code": "validation_error",
                "message": f"页数超限：{pages} 页 > 上限 {max_pages} 页，请拆分后分次上传",
            },
        )


def create_file(
    db: Session,
    user: User,
    case: AnalysisCase,
    upload: UploadFile,
    notes: str | None,
) -> ReportFile:
    content = upload.file.read()
    size = len(content)
    filename = upload.filename or "unnamed"
    mime = (upload.content_type or "").lower()
    validate_upload(filename, mime, size)
    _validate_pdf_pages(content, filename)

    ext = _ext_of(filename)
    storage_key = f"cases/{case.id}/{uuid.uuid4().hex}{ext}"
    get_storage().save(storage_key, content)
    checksum = hashlib.sha256(content).hexdigest()

    file = ReportFile(
        analysis_case_id=case.id,
        original_filename=filename,
        storage_key=storage_key,
        mime=mime,
        size=size,
        checksum=checksum,
        notes=notes,
        uploaded_by=user.id,
    )
    db.add(file)
    db.commit()
    db.refresh(file)

    task = ocr_task_service.create_task_for_file(db, file.id)
    ocr_task_service.dispatch(db, task)
    return file


def get_file_for_user(db: Session, user: User, file_id: int) -> ReportFile | None:
    """文件可见性随案例归属（本人创建）。"""
    file = db.get(ReportFile, file_id)
    if file is None:
        return None
    case = case_service.get_case_for_user(db, user, file.analysis_case_id)
    if case is None:
        return None
    return file


def list_files_for_case(db: Session, user: User, case_id: int) -> list[ReportFile]:
    if case_service.get_case_for_user(db, user, case_id) is None:
        return []
    return list(
        db.scalars(
            select(ReportFile)
            .where(ReportFile.analysis_case_id == case_id)
            .order_by(ReportFile.created_at.desc())
        ).all()
    )


def list_files_for_customer(
    db: Session, user: User, customer_id: int
) -> list[ReportFile]:
    cases = case_service.list_cases(db, user, customer_id=customer_id)
    if not cases:
        return []
    case_ids = [c.id for c in cases]
    return list(
        db.scalars(
            select(ReportFile)
            .where(ReportFile.analysis_case_id.in_(case_ids))
            .order_by(ReportFile.created_at.desc())
        ).all()
    )
