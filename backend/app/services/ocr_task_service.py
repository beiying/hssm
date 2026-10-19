"""OCR 任务状态机：pending → parsing → parsed / failed（全程留痕）。"""
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.ocr_task import (
    OcrTask,
    STATUS_FAILED,
    STATUS_PARSING,
    STATUS_PARSED,
    STATUS_PENDING,
)
from app.services.ocr_engine import MockOcrEngine, OcrParseError


def create_task_for_file(db: Session, file_id: int) -> OcrTask:
    task = OcrTask(file_id=file_id, status=STATUS_PENDING, engine=MockOcrEngine.name, is_demo=True)
    db.add(task)
    db.commit()
    db.refresh(task)
    return task


def get_task(db: Session, task_id: int) -> OcrTask | None:
    return db.get(OcrTask, task_id)


def run_task(db: Session, task: OcrTask) -> OcrTask:
    """同步执行解析（worker actor 与 inline 模式共用）。"""
    task.status = STATUS_PARSING
    task.started_at = datetime.now(UTC)
    db.commit()

    engine = MockOcrEngine()
    try:
        result: dict[str, Any] = engine.parse(task.file.original_filename, task.file.mime)
    except OcrParseError as exc:
        task.status = STATUS_FAILED
        task.error = str(exc)
        task.finished_at = datetime.now(UTC)
        db.commit()
        db.refresh(task)
        return task

    task.status = STATUS_PARSED
    task.result = result
    task.is_demo = bool(result.get("is_demo", True))
    task.finished_at = datetime.now(UTC)
    db.commit()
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
