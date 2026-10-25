"""OCR 任务状态机：pending → parsing → waiting_review → confirmed → calculable / failed。"""
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.ocr_indicator import OcrIndicator
from app.models.ocr_task import (
    OcrTask,
    STATUS_FAILED,
    STATUS_PARSING,
    STATUS_PENDING,
    STATUS_WAITING_REVIEW,
)
from app.ocr.provider import OcrParseError, get_ocr_provider
from app.services import indicator_service
from app.storage import get_storage
from app.storage.base import StorageError


def create_task_for_file(db: Session, file_id: int) -> OcrTask:
    task = OcrTask(
        file_id=file_id,
        status=STATUS_PENDING,
        engine=get_ocr_provider().name,
        is_demo=True,
    )
    db.add(task)
    db.commit()
    db.refresh(task)
    return task


def get_task(db: Session, task_id: int) -> OcrTask | None:
    return db.get(OcrTask, task_id)


def run_task(db: Session, task: OcrTask) -> OcrTask:
    """同步执行解析（worker actor 与 inline 模式共用）。

    文件字节从对象存储读取后交 Provider（引擎适配全部在 Provider 内部）；
    解析成功后 engine 列落具体路径标识（如 rapidocr/…），快照语义不变。
    """
    task.status = STATUS_PARSING
    task.started_at = datetime.now(UTC)
    db.commit()

    provider = get_ocr_provider()
    try:
        file_bytes = get_storage().read(task.file.storage_key)
        result: dict[str, Any] = provider.parse(
            file_bytes, task.file.mime, task.file.original_filename
        )
    except (OcrParseError, StorageError) as exc:
        task.status = STATUS_FAILED
        task.error = str(exc)
        task.finished_at = datetime.now(UTC)
        db.commit()
        db.refresh(task)
        return task

    task.result = result
    task.is_demo = bool(result.get("is_demo", True))
    task.engine = str(result.get("engine", provider.name))[:50]
    indicator_service.create_rows_from_result(db, task, result)
    task.status = STATUS_WAITING_REVIEW  # PRD 7.2：解析完成即待校验
    task.finished_at = datetime.now(UTC)
    db.commit()
    db.refresh(task)
    return task


def retry_task(db: Session, task: OcrTask) -> OcrTask:
    """重试：failed 任务，或 waiting_review 但无指标行的历史任务（如 G2 迁移数据）。

    清空旧产物与指标行后重新解析。
    """
    legacy_empty = task.status == STATUS_WAITING_REVIEW and len(task.indicators) == 0
    if task.status != STATUS_FAILED and not legacy_empty:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"code": "conflict", "message": "仅解析失败的任务可以重试"},
        )
    db.execute(delete(OcrIndicator).where(OcrIndicator.ocr_task_id == task.id))
    task.status = STATUS_PENDING
    task.error = None
    task.result = None
    task.started_at = None
    task.finished_at = None
    task.confirmed_by = None
    task.confirmed_at = None
    task.calculated_at = None
    db.commit()
    db.refresh(task)
    dispatch(db, task)
    db.refresh(task)
    return task


def dispatch(db: Session, task: OcrTask) -> None:
    """按配置分发：queue 模式交 Dramatiq actor，inline 模式进程内直接执行。"""
    from app.core.config import get_settings

    if get_settings().ocr_worker_mode == "inline":
        run_task(db, task)
        return
    from app.workers.ocr import run_ocr_task

    run_ocr_task.send(task.id)


def list_tasks_for_files(db: Session, file_ids: list[int]) -> dict[int, OcrTask]:
    if not file_ids:
        return {}
    tasks = db.scalars(select(OcrTask).where(OcrTask.file_id.in_(file_ids))).all()
    return {t.file_id: t for t in tasks}
