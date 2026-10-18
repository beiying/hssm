from datetime import date, datetime

from pydantic import BaseModel, Field


class CaseCreate(BaseModel):
    customer_id: int
    name: str = Field(min_length=1, max_length=200)
    case_date: date | None = None  # 缺省当天
    notes: str | None = None


class CaseOut(BaseModel):
    id: int
    customer_id: int
    name: str
    case_date: date
    status: str
    notes: str | None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class CaseListOut(BaseModel):
    items: list[CaseOut]
    total: int
