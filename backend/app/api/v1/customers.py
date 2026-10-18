from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.audit import logger as audit
from app.db.base import get_db
from app.models.user import User
from app.schemas.customer import CustomerCreate, CustomerListOut, CustomerOut
from app.services import customer_service

router = APIRouter(prefix="/customers", tags=["customers"])


def _to_out(customer, case_count: int) -> CustomerOut:
    out = CustomerOut.model_validate(customer)
    out.case_count = case_count
    return out


@router.get("", response_model=CustomerListOut)
def list_customers(
    search: str | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CustomerListOut:
    rows = customer_service.list_customers(db, current_user, search=search)
    items = [_to_out(c, cnt) for c, cnt in rows]
    return CustomerListOut(items=items, total=len(items))


@router.post("", response_model=CustomerOut, status_code=status.HTTP_201_CREATED)
def create_customer(
    payload: CustomerCreate,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CustomerOut:
    customer = customer_service.create_customer(db, current_user, payload)
    audit.record(
        db,
        event_type=audit.EVENT_CUSTOMER_CREATED,
        user_id=current_user.id,
        entity_type="customer",
        entity_id=customer.id,
        request=request,
    )
    return _to_out(customer, 0)


@router.get("/{customer_id}", response_model=CustomerOut)
def get_customer(
    customer_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CustomerOut:
    customer = customer_service.get_customer_for_user(db, current_user, customer_id)
    if customer is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)
    cases = customer.cases
    audit.record(
        db,
        event_type=audit.EVENT_VIEW_SENSITIVE_DATA,
        user_id=current_user.id,
        entity_type="customer",
        entity_id=customer.id,
        request=request,
    )
    return _to_out(customer, len(cases))
