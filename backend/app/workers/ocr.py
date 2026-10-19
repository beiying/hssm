"""OCR 任务 actor：由 Dramatiq worker 进程消费（queue 模式）。"""
import dramatiq

from app.db.base import SessionLocal
from app.services import ocr_task_service


@dramatiq.actor(max_retries=0)
def run_ocr_task(task_id: int) -> None:
    with SessionLocal() as db:
        task = ocr_task_service.get_task(db, task_id)
        if task is None or task.status not in ("pending",):
            return
        ocr_task_service.run_task(db, task)
