from datetime import datetime
from typing import Any

from pydantic import BaseModel

from app.schemas.indicator import OcrIndicatorOut


class OcrTaskOut(BaseModel):
    id: int
    file_id: int
    status: str
    engine: str
    is_demo: bool
    result: dict[str, Any] | None
    error: str | None
    started_at: datetime | None
    finished_at: datetime | None
    confirmed_by: int | None
    # 是否参与 AI 分析（迁移 0015，默认 true）
    selected_for_analysis: bool
    confirmed_at: datetime | None
    calculated_at: datetime | None
    created_at: datetime
    indicators: list[OcrIndicatorOut] = []

    model_config = {"from_attributes": True}


class OcrTaskConfirmOut(BaseModel):
    task: OcrTaskOut
    note: str | None


class OcrTaskFileBrief(BaseModel):
    id: int
    original_filename: str
    mime: str

    model_config = {"from_attributes": True}


class OcrTaskCaseBrief(BaseModel):
    id: int
    name: str

    model_config = {"from_attributes": True}


class OcrTaskCustomerBrief(BaseModel):
    id: int
    name: str

    model_config = {"from_attributes": True}


class OcrTaskListItem(BaseModel):
    """待校验工作列表项：任务 + 文件/案例/客户上下文。"""

    id: int
    status: str
    engine: str
    is_demo: bool
    selected_for_analysis: bool
    error: str | None
    finished_at: datetime | None
    confirmed_at: datetime | None
    calculated_at: datetime | None
    created_at: datetime
    file: OcrTaskFileBrief
    case: OcrTaskCaseBrief
    customer: OcrTaskCustomerBrief


class OcrTaskListOut(BaseModel):
    items: list[OcrTaskListItem]
    total: int


class OcrSelectionIn(BaseModel):
    """勾选参与 AI 分析（仅 calculable 任务可改）。"""

    selected: bool
