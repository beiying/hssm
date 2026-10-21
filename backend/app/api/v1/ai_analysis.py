"""AI 分析 API（G6）：启动/查询/重试/取消/医生审核。

权限沿用 G1 语义：案例仅本人可见（他人资源一律 404）；任务级端点经
task → case 归属校验。发布给客户的路径归 G10，本组端点全部医生端。
"""
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.ai import service as ai_service
from app.ai.service import get_case_analysis
from app.api.deps import get_current_user
from app.audit import logger as audit
from app.db.base import get_db
from app.models.analysis_case import AnalysisCase
from app.models.user import User
from app.schemas.ai import AiTaskBrief, CaseAiAnalysisOut, DoctorReviewIn
from app.services.case_service import get_case_for_user

router = APIRouter(tags=["ai-analysis"])


def _get_case_for_user(db: Session, user: User, case_id: int) -> AnalysisCase:
    case = get_case_for_user(db, user, case_id)
    if case is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)
    return case


def _get_task_for_user(db: Session, user: User, task_id: int):
    task = ai_service.get_task(db, task_id)
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)
    _get_case_for_user(db, user, task.case_id)  # 归属校验：他人任务一律 404
    return task


@router.post("/cases/{case_id}/ai-analysis/start", response_model=CaseAiAnalysisOut)
def start_analysis(
    case_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CaseAiAnalysisOut:
    """启动 AI 异步分析（门禁：无 State 结果 409；进行中任务 409）。

    LLM 只做检索后的解释与表达，不产生结构化医学结论；重新分析对已完成
    案例再次 start，历史任务与版本全保留。
    """
    case = _get_case_for_user(db, current_user, case_id)
    task = ai_service.start_analysis(db, current_user, case)
    audit.record(
        db,
        event_type=audit.EVENT_AI_ANALYSIS_STARTED,
        user_id=current_user.id,
        entity_type="analysis_case",
        entity_id=case.id,
        meta={"task_id": task.id, "model_version": task.model_version},
        request=request,
    )
    return get_case_analysis(db, case)


@router.get("/cases/{case_id}/ai-analysis", response_model=CaseAiAnalysisOut)
def get_analysis(
    case_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CaseAiAnalysisOut:
    """最新任务 + 当前生效版本（解释+引用）；未分析显式空态。"""
    case = _get_case_for_user(db, current_user, case_id)
    return get_case_analysis(db, case)


@router.post("/ai-analysis/tasks/{task_id}/retry", response_model=AiTaskBrief)
def retry(
    task_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AiTaskBrief:
    """重试失败任务（仅 failed → 重新执行）。"""
    task = _get_task_for_user(db, current_user, task_id)
    task = ai_service.retry_task(db, task)
    audit.record(
        db,
        event_type=audit.EVENT_AI_ANALYSIS_RETRIED,
        user_id=current_user.id,
        entity_type="ai_analysis_task",
        entity_id=task.id,
        meta={"case_id": task.case_id},
        request=request,
    )
    return task


@router.post("/ai-analysis/tasks/{task_id}/cancel", response_model=AiTaskBrief)
def cancel(
    task_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AiTaskBrief:
    """取消进行中任务（仅 pending/running）。"""
    task = _get_task_for_user(db, current_user, task_id)
    task = ai_service.cancel_task(db, task)
    audit.record(
        db,
        event_type=audit.EVENT_AI_ANALYSIS_CANCELLED,
        user_id=current_user.id,
        entity_type="ai_analysis_task",
        entity_id=task.id,
        meta={"case_id": task.case_id},
        request=request,
    )
    return task


@router.post(
    "/ai-analysis/tasks/{task_id}/doctor-review", response_model=CaseAiAnalysisOut
)
def doctor_review(
    task_id: int,
    payload: DoctorReviewIn,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CaseAiAnalysisOut:
    """医生审核：采纳/存疑/编辑（reason 必填；编辑生成新版本层，原始不可覆盖）。"""
    task = _get_task_for_user(db, current_user, task_id)
    version = ai_service.doctor_review(db, current_user, task, payload)
    audit.record(
        db,
        event_type=audit.EVENT_AI_DOCTOR_REVIEWED,
        user_id=current_user.id,
        entity_type="analysis_case",
        entity_id=task.case_id,
        meta={
            "task_id": task.id,
            "action": payload.action,
            "version_id": version.id,
            "layer": version.layer,
        },
        request=request,
    )
    case = _get_case_for_user(db, current_user, task.case_id)
    return get_case_analysis(db, case)
