from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.audit import logger as audit
from app.db.base import get_db
from app.models.analysis_case import AnalysisCase
from app.models.user import User
from app.schemas.intervention import (
    CaseInterventionsOut,
    DoctorReviewIn,
    InterventionCategoryOut,
)
from app.services import intervention_service
from app.services.case_service import get_case_for_user

router = APIRouter(prefix="/cases/{case_id}/interventions", tags=["interventions"])


def _get_case_for_user(db: Session, user: User, case_id: int) -> AnalysisCase:
    """案例可见性沿用 G1 语义：仅本人创建的案例，他人资源一律 404。"""
    case = get_case_for_user(db, user, case_id)
    if case is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)
    return case


@router.post("/calculate")
def calculate_interventions_retired(
    case_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """分步干预计算已退役：三引擎 AI 分析为唯一分析入口（引擎保留供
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


@router.get("", response_model=CaseInterventionsOut)
def get_interventions(
    case_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CaseInterventionsOut:
    """恒定五类 + 逐类结果（条目快照含理由文案）+ 复查建议 +
    商品映射空态 + 最新 execution 追溯（禁忌过滤/冲突裁决）。

    未计算时返回显式空态（五类恒定返回，无第六类）。
    """
    case = _get_case_for_user(db, current_user, case_id)
    return intervention_service.get_case_interventions(db, case)


@router.put("/{category}/doctor-review", response_model=InterventionCategoryOut)
def doctor_review(
    case_id: int,
    category: str,
    payload: DoctorReviewIn,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> InterventionCategoryOut:
    """医生复核结论（adopted/adjusted/queried）：与算法结果分存，
    覆盖留痕（原因、人、时间）。"""
    case = _get_case_for_user(db, current_user, case_id)
    result = intervention_service.doctor_review_intervention(
        db, current_user, case, category, payload
    )
    audit.record(
        db,
        event_type=audit.EVENT_INTERVENTION_DOCTOR_REVIEWED,
        user_id=current_user.id,
        entity_type="analysis_case",
        entity_id=case.id,
        meta={
            "category": category,
            "doctor_final_status": payload.status,
            "algorithm_status": result.status,
            "algorithm_empty_reason": result.empty_reason,
        },
        request=request,
    )
    return result
