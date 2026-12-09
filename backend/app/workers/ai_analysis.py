"""AI 分析任务 actor：由 Dramatiq worker 进程消费（queue 模式）。"""
import dramatiq

from app.ai import service as ai_service
from app.ai.observability import flush_observability, init_observability
from app.db.base import SessionLocal


@dramatiq.actor(max_retries=0)
def run_ai_analysis_task(task_id: int) -> None:
    init_observability()
    try:
        with SessionLocal() as db:
            task = ai_service.get_task(db, task_id)
            if task is None or task.status != "pending":
                return  # 已取消/重复投递：不执行
            ai_service.run_task(db, task)
    finally:
        flush_observability()
