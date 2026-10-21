from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.audit import logger as audit
from app.db.base import get_db
from app.models.analysis_case import AnalysisCase
from app.models.user import User
from app.schemas.risk import (
    CaseRiskOut,
    DoctorReviewIn,
    RiskCalculateOut,
    RiskResultOut,
)
from app.services import risk_service
from app.services.case_service import get_case_for_user

router = APIRouter(prefix="/cases/{case_id}/risk", tags=["risk"])


def _get_case_for_user(db: Session, user: User, case_id: int) -> AnalysisCase:
    """案例可见性沿用 G1 语义：仅本人创建的案例，他人资源一律 404。"""
    case = get_case_for_user(db, user, case_id)
    if case is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)
    return case


@router.post("/calculate", response_model=RiskCalculateOut)
def calculate_risk(
    case_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RiskCalculateOut:
    """执行白名单风险计算（同步，毫秒级规则引擎；等级不由 LLM 生成）。

    门禁：案例须已有 State 计算结果；每次计算生成新 execution（历史全保留），
    结果刷新 algorithm 侧、不触碰医生复核结论；演示规则 is_demo 全链路标注。
    """
    case = _get_case_for_user(db, current_user, case_id)
    result = risk_service.calculate_case_risk(db, current_user, case)
    audit.record(
        db,
        event_type=audit.EVENT_RISK_CALCULATED,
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


@router.get("", response_model=CaseRiskOut)
def get_risk(
    case_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CaseRiskOut:
    """白名单恒定类别 + 逐类结果与引用快照 + 最新 execution 追溯。

    未计算时返回显式空态（definitions 恒定返回，白名单外类别永不出现）。
    """
    case = _get_case_for_user(db, current_user, case_id)
    return risk_service.get_case_risk(db, case)


@router.put("/{code}/doctor-review", response_model=RiskResultOut)
def doctor_review(
    case_id: int,
    code: str,
    payload: DoctorReviewIn,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RiskResultOut:
    """医生复核结论：与算法结果分存，覆盖留痕（原因、人、时间）。"""
    case = _get_case_for_user(db, current_user, case_id)
    result = risk_service.doctor_review_risk(
        db, current_user, case, code, payload
    )
    audit.record(
        db,
        event_type=audit.EVENT_RISK_DOCTOR_REVIEWED,
        user_id=current_user.id,
        entity_type="analysis_case",
        entity_id=case.id,
        meta={
            "definition_code": code,
            "doctor_final_status": payload.status,
            "doctor_final_level": payload.level,
            "algorithm_status": result.status,
            "algorithm_level": result.level,
        },
        request=request,
    )
    return result
