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


@router.post("/calculate")
def calculate_risk_retired(
    case_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """分步风险计算已退役：三引擎 AI 分析为唯一分析入口（引擎保留供
    admin 试算，规则码经 AI 引用转参考语料）。"""
    _get_case_for_user(db, current_user, case_id)  # 归属校验先行（404 隔离语义不变）
    raise HTTPException(
        status_code=status.HTTP_410_GONE,
        detail={
            "code": "gone",
            "message": "分步计算端点已退役：请使用一次 AI 分析"
            "（POST /api/v1/cases/{case_id}/ai-analysis）完成 State/风险/"
            "干预全部分析",
        },
    )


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
