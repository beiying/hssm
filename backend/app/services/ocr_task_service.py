"""OCR 任务状态机：pending → parsing → waiting_review → confirmed → calculable / failed。"""
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.ocr_indicator import OcrIndicator
from app.models.ocr_task import (
    OcrTask,
    STATUS_CALCULABLE,
    STATUS_CANCELLED,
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


def set_selection(db: Session, task: OcrTask, selected: bool) -> OcrTask:
    """勾选 / 取消勾选参与 AI 分析（用户 2026-12-04）：仅 calculable 任务可改——未确认
    校验的报告尚无计算资格，确认后默认选中。取消勾选全链路不参与（AI 输入 / 指标 Tab /
    报告 / 发布门禁），重新勾选即恢复；修改只影响下一次分析，既有结果与已发布快照不变。"""
    if task.status != STATUS_CALCULABLE:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "conflict",
                "message": "仅校验确认（可计算）的报告可设置是否参与分析",
            },
        )
    task.selected_for_analysis = selected
    db.commit()
    db.refresh(task)
    return task


def cancel_task(db: Session, task: OcrTask) -> OcrTask:
    """取消：仅 pending 任务（与 AI 任务取消同语义）。

    为队列消息丢失的僵尸 pending（redis 无持久化 + 服务重启遗留）提供出口：
    取消仅改状态留痕，不删数据；需要清理走任务级删除（calculable 仍禁删）。
    parsing 及之后的状态不可取消——解析在 worker 进程内执行，DB 改状态无法中止。
    """
    if task.status != STATUS_PENDING:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "conflict",
                "message": "仅排队中的任务可以取消（解析中/已完成任务请等待或删除）",
            },
        )
    task.status = STATUS_CANCELLED
    task.finished_at = datetime.now(UTC)
    db.commit()
    db.refresh(task)
    return task


def delete_task_with_file(db: Session, task: OcrTask) -> dict:
    """删除上传记录（任务级）：级联任务+指标行+报告文件，并清理存储字节。

    门禁：calculable 任务已进入计算链路（State/风险/干预可能已消费其数据），
    删除将破坏既有医学结论的可追溯性 → 409；其余状态（待校验/失败/已确认
    未计算）可删。返回审计用元信息（调用方记录 ocr_task_deleted）。
    """
    from fastapi import HTTPException
    from fastapi import status as http_status

    if task.status == STATUS_CALCULABLE:
        raise HTTPException(
            status_code=http_status.HTTP_409_CONFLICT,
            detail={
                "code": "conflict",
                "message": (
                    "该任务已进入可计算状态（下游健康分析可能已引用其数据），"
                    "删除会破坏结论溯源，不可删除"
                ),
            },
        )
    file = task.file
    # 先取快照（删除后属性不可再访问）
    meta = {
        "file_id": file.id,
        "filename": file.original_filename,
        "task_status": task.status,
        "indicator_rows": len(task.indicators),
        "reviewed_rows": sum(1 for r in task.indicators if not r.needs_review),
    }
    try:
        get_storage().delete(file.storage_key)
        meta["storage_cleaned"] = True
    except Exception:
        meta["storage_cleaned"] = False  # 字节残留为孤儿对象（运维清理），元数据删除不受阻
    db.delete(task)  # 指标行经 cascade=all, delete-orphan 级联
    db.delete(file)
    db.commit()
    return meta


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
