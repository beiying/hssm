from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.audit import logger as audit
from app.db.base import get_db
from app.models.analysis_case import AnalysisCase
from app.models.customer import Customer
from app.models.ocr_indicator import OcrIndicator
from app.models.ocr_task import OcrTask
from app.models.report_file import ReportFile
from app.models.user import User
from app.schemas.indicator import (
    OcrIndicatorBatchDeleteIn,
    OcrIndicatorBatchReviewIn,
    OcrIndicatorOut,
    OcrIndicatorUpdateIn,
)
from app.schemas.ocr_task import (
    OcrSelectionIn,
    OcrTaskCaseBrief,
    OcrTaskConfirmOut,
    OcrTaskCustomerBrief,
    OcrTaskFileBrief,
    OcrTaskListItem,
    OcrTaskListOut,
    OcrTaskOut,
)
from app.services import indicator_service, ocr_task_service, report_file_service
from app.services.ocr_task_service import get_task

router = APIRouter(prefix="/ocr", tags=["ocr"])


def _get_task_for_user(db: Session, user: User, task_id: int) -> OcrTask:
    """任务可见性随所属文件（→案例→本人），他人资源一律 404。"""
    task = get_task(db, task_id)
    if task is None or report_file_service.get_file_for_user(db, user, task.file_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)
    return task


def _get_row_for_user(db: Session, user: User, task_id: int, row_id: int) -> OcrIndicator:
    task = _get_task_for_user(db, user, task_id)
    row = indicator_service.get_row(db, row_id)
    if row is None or row.ocr_task_id != task.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)
    return row


@router.get("/tasks", response_model=OcrTaskListOut)
def list_my_ocr_tasks(
    status_filter: Annotated[str | None, Query(alias="status")] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OcrTaskListOut:
    """当前用户的 OCR 任务工作列表（含文件/案例/客户上下文）。"""
    stmt = (
        select(OcrTask, ReportFile, AnalysisCase, Customer)
        .join(ReportFile, OcrTask.file_id == ReportFile.id)
        .join(AnalysisCase, ReportFile.analysis_case_id == AnalysisCase.id)
        .join(Customer, AnalysisCase.customer_id == Customer.id)
        .where(AnalysisCase.created_by == current_user.id)
        .order_by(OcrTask.created_at.desc())
    )
    if status_filter is not None:
        stmt = stmt.where(OcrTask.status == status_filter)
    rows = db.execute(stmt).all()
    items = [
        OcrTaskListItem(
            id=task.id,
            status=task.status,
            engine=task.engine,
            is_demo=task.is_demo,
            selected_for_analysis=task.selected_for_analysis,
            error=task.error,
            finished_at=task.finished_at,
            confirmed_at=task.confirmed_at,
            calculated_at=task.calculated_at,
            created_at=task.created_at,
            file=OcrTaskFileBrief.model_validate(report_file),
            case=OcrTaskCaseBrief.model_validate(case),
            customer=OcrTaskCustomerBrief.model_validate(customer),
        )
        for task, report_file, case, customer in rows
    ]
    return OcrTaskListOut(items=items, total=len(items))


@router.get("/tasks/{task_id}", response_model=OcrTaskOut)
def get_ocr_task(
    task_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OcrTaskOut:
    task = _get_task_for_user(db, current_user, task_id)
    return OcrTaskOut.model_validate(task)


@router.put("/tasks/{task_id}/indicators/{row_id}", response_model=OcrIndicatorOut)
def update_ocr_indicator(
    task_id: int,
    row_id: int,
    payload: OcrIndicatorUpdateIn,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OcrIndicatorOut:
    row = _get_row_for_user(db, current_user, task_id, row_id)
    row = indicator_service.update_row(db, current_user, row, payload.model_fields_set, payload)
    audit.record(
        db,
        event_type=audit.EVENT_OCR_INDICATOR_EDITED,
        user_id=current_user.id,
        entity_type="ocr_indicator",
        entity_id=row.id,
        meta={
            "task_id": task_id,
            "reviewed": payload.reviewed,
            "changed": sorted(payload.model_fields_set),
        },
        request=request,
    )
    return OcrIndicatorOut.model_validate(row)


@router.delete("/tasks/{task_id}/indicators/{row_id}")
def delete_ocr_indicator(
    task_id: int,
    row_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """删除单行（仅待校验态；误识别/无关行的人工裁决，审计留痕）。"""
    task = _get_task_for_user(db, current_user, task_id)
    rows = indicator_service.delete_rows(db, current_user, task, [row_id])
    row = rows[0]
    audit.record(
        db,
        event_type=audit.EVENT_OCR_INDICATOR_DELETED,
        user_id=current_user.id,
        entity_type="ocr_indicator",
        entity_id=row.id,
        meta={
            "task_id": task_id,
            "raw_name": row.raw_name,
            "raw_value": row.raw_value,
            "batch": False,
        },
        request=request,
    )
    return {"deleted": 1}


@router.post("/tasks/{task_id}/indicators/batch-review")
def batch_review_ocr_indicators(
    task_id: int,
    payload: OcrIndicatorBatchReviewIn,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """批量确认指标行：标记已对照原件（处置完成）；原子校验属主，单条审计事件。"""
    task = _get_task_for_user(db, current_user, task_id)
    rows = indicator_service.review_rows(db, current_user, task, payload.row_ids)
    audit.record(
        db,
        event_type=audit.EVENT_OCR_INDICATOR_BATCH_REVIEWED,
        user_id=current_user.id,
        entity_type="ocr_task",
        entity_id=task.id,
        meta={
            "task_id": task_id,
            "count": len(rows),
            "row_ids": payload.row_ids,
        },
        request=request,
    )
    return {
        "reviewed": len(rows),
        "indicators": [OcrIndicatorOut.model_validate(r) for r in rows],
    }


@router.post("/tasks/{task_id}/indicators/batch-delete")
def batch_delete_ocr_indicators(
    task_id: int,
    payload: OcrIndicatorBatchDeleteIn,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """批量删除指标行：全量校验属主后原子删除，单条审计事件挂任务。"""
    task = _get_task_for_user(db, current_user, task_id)
    rows = indicator_service.delete_rows(db, current_user, task, payload.row_ids)
    audit.record(
        db,
        event_type=audit.EVENT_OCR_INDICATOR_DELETED,
        user_id=current_user.id,
        entity_type="ocr_task",
        entity_id=task.id,
        meta={
            "task_id": task_id,
            "count": len(rows),
            "row_ids": payload.row_ids,
            "names": [r.raw_name for r in rows],
            "batch": True,
        },
        request=request,
    )
    return {"deleted": len(rows)}


@router.post("/tasks/{task_id}/confirm", response_model=OcrTaskConfirmOut)
def confirm_ocr_task(
    task_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OcrTaskConfirmOut:
    task = _get_task_for_user(db, current_user, task_id)
    task, note = indicator_service.confirm_task(db, current_user, task)
    audit.record(
        db,
        event_type=audit.EVENT_OCR_CONFIRMED,
        user_id=current_user.id,
        entity_type="ocr_task",
        entity_id=task.id,
        meta={"status": task.status, "note": note},
        request=request,
    )
    return OcrTaskConfirmOut(task=OcrTaskOut.model_validate(task), note=note)


@router.post("/tasks/{task_id}/retry", response_model=OcrTaskOut)
def retry_ocr_task(
    task_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OcrTaskOut:
    task = _get_task_for_user(db, current_user, task_id)
    task = ocr_task_service.retry_task(db, task)
    audit.record(
        db,
        event_type=audit.EVENT_OCR_TASK_RETRIED,
        user_id=current_user.id,
        entity_type="ocr_task",
        entity_id=task.id,
        request=request,
    )
    return OcrTaskOut.model_validate(task)


@router.post("/tasks/{task_id}/cancel", response_model=OcrTaskOut)
def cancel_ocr_task(
    task_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OcrTaskOut:
    """取消排队中的任务（仅 pending；僵尸遗留出口，与 AI 任务取消同语义）。"""
    task = _get_task_for_user(db, current_user, task_id)
    task = ocr_task_service.cancel_task(db, task)
    audit.record(
        db,
        event_type=audit.EVENT_OCR_TASK_CANCELLED,
        user_id=current_user.id,
        entity_type="ocr_task",
        entity_id=task.id,
        request=request,
    )
    return OcrTaskOut.model_validate(task)


@router.patch("/tasks/{task_id}/selection", response_model=OcrTaskOut)
def update_ocr_task_selection(
    task_id: int,
    payload: OcrSelectionIn,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OcrTaskOut:
    """勾选 / 取消勾选参与 AI 分析（仅 calculable；修改只影响下一次分析；审计留痕）。"""
    task = _get_task_for_user(db, current_user, task_id)
    task = ocr_task_service.set_selection(db, task, payload.selected)
    audit.record(
        db,
        event_type=audit.EVENT_OCR_TASK_SELECTION_CHANGED,
        user_id=current_user.id,
        entity_type="ocr_task",
        entity_id=task.id,
        meta={"selected": payload.selected},
        request=request,
    )
    return OcrTaskOut.model_validate(task)


@router.delete("/tasks/{task_id}")
def delete_ocr_task(
    task_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """删除上传记录（任务级）：级联文件+指标行+存储字节；calculable 409 保溯源。"""
    task = _get_task_for_user(db, current_user, task_id)
    meta = ocr_task_service.delete_task_with_file(db, task)
    audit.record(
        db,
        event_type=audit.EVENT_OCR_TASK_DELETED,
        user_id=current_user.id,
        entity_type="ocr_task",
        entity_id=task_id,
        meta=meta,
        request=request,
    )
    return {"deleted": "task_with_file"}
