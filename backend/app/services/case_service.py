from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.analysis_case import AnalysisCase
from app.models.user import User
from app.schemas.case import CaseCreate
from app.services.customer_service import get_customer_for_user


class CustomerNotAccessible(Exception):
    """目标客户不存在或不属于当前用户。"""


def create_case(db: Session, user: User, data: CaseCreate) -> AnalysisCase:
    if get_customer_for_user(db, user, data.customer_id) is None:
        raise CustomerNotAccessible(str(data.customer_id))
    case = AnalysisCase(
        customer_id=data.customer_id,
        name=data.name,
        case_date=data.case_date or date.today(),
        notes=data.notes,
        created_by=user.id,
        status="created",
    )
    db.add(case)
    db.commit()
    db.refresh(case)
    return case


def list_cases(
    db: Session, user: User, customer_id: int | None = None
) -> list[AnalysisCase]:
    stmt = select(AnalysisCase).where(AnalysisCase.created_by == user.id)
    if customer_id is not None:
        stmt = stmt.where(AnalysisCase.customer_id == customer_id)
    stmt = stmt.order_by(AnalysisCase.created_at.desc())
    return list(db.scalars(stmt).all())


def get_case_for_user(db: Session, user: User, case_id: int) -> AnalysisCase | None:
    return db.scalar(
        select(AnalysisCase).where(
            AnalysisCase.id == case_id, AnalysisCase.created_by == user.id
        )
    )
