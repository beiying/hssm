from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.audit import logger as audit
from app.db.base import get_db
from app.models.analysis_case import AnalysisCase
from app.models.user import User
from app.schemas.state import (
    CaseStateOut,
    DoctorFinalIn,
    StateCalculateOut,
    SystemStateOut,
)
from app.services import state_service
from app.services.case_service import get_case_for_user

router = APIRouter(prefix="/cases/{case_id}/state", tags=["state"])


def _get_case_for_user(db: Session, user: User, case_id: int) -> AnalysisCase:
    """案例可见性沿用 G1 语义：仅本人创建的案例，他人资源一律 404。"""
    case = get_case_for_user(db, user, case_id)
    if case is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)
    return case


@router.post("/calculate", response_model=StateCalculateOut)
def calculate_state(
    case_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StateCalculateOut:
    """执行 State 计算（结构化结论仅由规则引擎产生，LLM 不参与）。

    每次计算生成新 execution（历史全保留），结果刷新 algorithm 侧、
    不触碰医生最终结论；演示规则 is_demo 全链路标注。
    """
    case = _get_case_for_user(db, current_user, case_id)
    result = state_service.calculate_case_state(db, current_user, case)
    audit.record(
        db,
        event_type=audit.EVENT_STATE_CALCULATED,
        user_id=current_user.id,
        entity_type="analysis_case",
        entity_id=case.id,
        meta={
            "execution_id": result.execution.id,
            "rule_set_version": result.execution.rule_set_version,
            "summary": result.summary,
        },
        request=request,
    )
    return result


@router.get("", response_model=CaseStateOut)
def get_state(
    case_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CaseStateOut:
    """最新各系统结果 + 追溯摘要；未计算时返回显式空态（恒定八系统）。"""
    case = _get_case_for_user(db, current_user, case_id)
    return state_service.get_case_state(db, case)


@router.put("/{system}/doctor-final", response_model=SystemStateOut)
def set_doctor_final(
    case_id: int,
    system: str,
    payload: DoctorFinalIn,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SystemStateOut:
    """医生最终结论：与算法结果分存，覆盖留痕（原因、人、时间）。"""
    case = _get_case_for_user(db, current_user, case_id)
    result = state_service.set_doctor_final(
        db, current_user, case, system, payload.state, payload.reason.strip()
    )
    audit.record(
        db,
        event_type=audit.EVENT_STATE_DOCTOR_OVERRIDE,
        user_id=current_user.id,
        entity_type="analysis_case",
        entity_id=case.id,
        meta={
            "system": system,
            "doctor_final_state": payload.state,
            "algorithm_state": result.algorithm_state,
        },
        request=request,
    )
    return result
