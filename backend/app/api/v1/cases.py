from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.audit import logger as audit
from app.db.base import get_db
from app.models.user import User
from app.schemas.case import CaseCreate, CaseListOut, CaseOut
from app.services import case_service

router = APIRouter(prefix="/cases", tags=["cases"])


@router.get("", response_model=CaseListOut)
def list_cases(
    customer_id: int | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CaseListOut:
    cases = case_service.list_cases(db, current_user, customer_id=customer_id)
    return CaseListOut(items=[CaseOut.model_validate(c) for c in cases], total=len(cases))


@router.post("", response_model=CaseOut, status_code=status.HTTP_201_CREATED)
def create_case(
    payload: CaseCreate,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CaseOut:
    try:
        case = case_service.create_case(db, current_user, payload)
    except case_service.CustomerNotAccessible:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND) from None
    audit.record(
        db,
        event_type=audit.EVENT_CASE_CREATED,
        user_id=current_user.id,
        entity_type="analysis_case",
        entity_id=case.id,
        meta={"customer_id": case.customer_id},
        request=request,
    )
    return CaseOut.model_validate(case)


@router.get("/{case_id}", response_model=CaseOut)
def get_case(
    case_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CaseOut:
    case = case_service.get_case_for_user(db, current_user, case_id)
    if case is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)
    audit.record(
        db,
        event_type=audit.EVENT_VIEW_SENSITIVE_DATA,
        user_id=current_user.id,
        entity_type="analysis_case",
        entity_id=case.id,
        request=request,
    )
    return CaseOut.model_validate(case)
