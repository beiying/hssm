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
    InterventionCalculateOut,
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


@router.post("/calculate", response_model=InterventionCalculateOut)
def calculate_interventions(
    case_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> InterventionCalculateOut:
    """执行一次干预计算（同步，规则引擎毫秒级；LLM 不参与任何干预结论）。

    门禁：案例须已算 State 与 Risk（对齐侧栏流程 状态→风险→干预）；
    每次计算生成新 execution（历史全保留），结果刷新 algorithm 侧、
    不触碰医生复核结论；物理修复/精准抗衰无批准白名单恒空态；
    商品/服务映射恒空表空态。演示规则 is_demo 全链路标注。
    """
    case = _get_case_for_user(db, current_user, case_id)
    result = intervention_service.calculate_case_interventions(
        db, current_user, case
    )
    audit.record(
        db,
        event_type=audit.EVENT_INTERVENTION_CALCULATED,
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
