from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.analysis_case import AnalysisCase
from app.models.customer import Customer
from app.models.user import User
from app.schemas.customer import CustomerCreate


def create_customer(db: Session, user: User, data: CustomerCreate) -> Customer:
    customer = Customer(**data.model_dump(), created_by=user.id)
    db.add(customer)
    db.commit()
    db.refresh(customer)
    return customer


def _case_count_subquery(db: Session):
    return (
        select(AnalysisCase.customer_id, func.count(AnalysisCase.id).label("cnt"))
        .group_by(AnalysisCase.customer_id)
        .subquery()
    )


def list_customers(
    db: Session, user: User, search: str | None = None
) -> list[tuple[Customer, int]]:
    """当前用户创建的客户列表（含案例数）。"""
    counts = _case_count_subquery(db)
    stmt = (
        select(Customer, func.coalesce(counts.c.cnt, 0))
        .outerjoin(counts, counts.c.customer_id == Customer.id)
        .where(Customer.created_by == user.id)
        .order_by(Customer.created_at.desc())
    )
    if search:
        stmt = stmt.where(Customer.name.ilike(f"%{search}%"))
    return list(db.execute(stmt).all())


def get_customer_for_user(db: Session, user: User, customer_id: int) -> Customer | None:
    """仅返回属于当前用户的客户（越权与不存在同视为 None→404）。"""
    return db.scalar(
        select(Customer).where(
            Customer.id == customer_id, Customer.created_by == user.id
        )
    )
