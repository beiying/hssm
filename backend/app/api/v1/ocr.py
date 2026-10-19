from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.base import get_db
from app.models.user import User
from app.schemas.ocr_task import OcrTaskOut
from app.services import report_file_service
from app.services.ocr_task_service import get_task

router = APIRouter(prefix="/ocr", tags=["ocr"])


@router.get("/tasks/{task_id}", response_model=OcrTaskOut)
def get_ocr_task(
    task_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OcrTaskOut:
    task = get_task(db, task_id)
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)
    # 任务可见性随所属文件（→案例→本人）
    if report_file_service.get_file_for_user(db, current_user, task.file_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)
    return OcrTaskOut.model_validate(task)
