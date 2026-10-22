from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.audit import logger as audit
from app.db.base import get_db
from app.models.analysis_case import AnalysisCase
from app.models.indicator_dictionary import IndicatorDictionary
from app.models.user import User
from app.schemas.indicator import (
    CaseIndicatorsOut,
    DoctorMarkIn,
    IndicatorDictionaryListOut,
    IndicatorDictionaryOut,
    IndicatorMarkRowOut,
)
from app.services import indicator_mark_service
from app.services.case_service import get_case_for_user

router = APIRouter(tags=["indicators"])


def _get_case_for_user(db: Session, user: User, case_id: int) -> AnalysisCase:
    """案例可见性沿用 G1 语义：仅本人创建的案例，他人资源一律 404。"""
    case = get_case_for_user(db, user, case_id)
    if case is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)
    return case


@router.get("/indicator-dictionary", response_model=IndicatorDictionaryListOut)
def list_indicator_dictionary(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> IndicatorDictionaryListOut:
    """标准指标字典（只读）。D02 未交付：当前全部为 is_demo 演示夹具。"""
    entries = list(
        db.scalars(
            select(IndicatorDictionary).order_by(
                IndicatorDictionary.category, IndicatorDictionary.code
            )
        ).all()
    )
    return IndicatorDictionaryListOut(
        items=[IndicatorDictionaryOut.model_validate(e) for e in entries],
        total=len(entries),
    )


@router.get("/cases/{case_id}/indicators", response_model=CaseIndicatorsOut)
def get_case_indicator_marks(
    case_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CaseIndicatorsOut:
    """案例级异常指标标记汇总（G9）。

    仅已确认可计算（calculable）任务的指标行；三态派生为数据层几何比较
    （临界规则演示参数全链路标注）；医生标注与算法派生分存；
    state_usage 只读联动最新 State 计算留痕。
    """
    case = _get_case_for_user(db, current_user, case_id)
    return indicator_mark_service.get_case_indicators(db, case)


@router.put(
    "/cases/{case_id}/indicators/{row_id}/doctor-mark",
    response_model=IndicatorMarkRowOut,
)
def set_indicator_doctor_mark(
    case_id: int,
    row_id: int,
    payload: DoctorMarkIn,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> IndicatorMarkRowOut:
    """医生覆盖标注：三态 + 人工备注，留痕人/时间；算法派生与 flag 不动。"""
    case = _get_case_for_user(db, current_user, case_id)
    note = (payload.note or "").strip() or None
    result = indicator_mark_service.set_doctor_mark(
        db, current_user, case, row_id, payload.mark, note
    )
    audit.record(
        db,
        event_type=audit.EVENT_INDICATOR_DOCTOR_MARKED,
        user_id=current_user.id,
        entity_type="analysis_case",
        entity_id=case.id,
        meta={
            "row_id": row_id,
            "mark": payload.mark,
            "note_provided": note is not None,
        },
        request=request,
    )
    return result
