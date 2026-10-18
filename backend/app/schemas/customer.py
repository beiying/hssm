from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

Gender = Literal["male", "female", "other"]


class CustomerCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    gender: Gender | None = None
    birth_date: date | None = None
    phone: str | None = Field(default=None, max_length=30)
    notes: str | None = None


class CustomerOut(BaseModel):
    id: int
    name: str
    gender: Gender | None
    birth_date: date | None
    phone: str | None
    notes: str | None
    case_count: int = 0
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class CustomerListOut(BaseModel):
    items: list[CustomerOut]
    total: int
