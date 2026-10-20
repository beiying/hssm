from datetime import datetime
from typing import Any

from pydantic import BaseModel


class IndicatorDictionaryOut(BaseModel):
    id: int
    code: str
    standard_name: str
    aliases: list[str]
    category: str
    standard_unit: str
    unit_conversion: list[dict[str, Any]] | None
    is_demo: bool
    source: str
    version: str
    created_at: datetime

    model_config = {"from_attributes": True}


class IndicatorDictionaryListOut(BaseModel):
    items: list[IndicatorDictionaryOut]
    total: int


class OcrIndicatorOut(BaseModel):
    id: int
    ocr_task_id: int
    raw_name: str
    raw_value: str | None
    raw_unit: str | None
    raw_reference_range: str | None
    confidence: float | None
    flag: str
    needs_review: bool
    normalized_indicator_id: int | None
    normalized_value: float | None
    normalized_unit: str | None
    ocr_original: dict[str, Any]
    edited_by: int | None
    edited_at: datetime | None
    reviewed_by: int | None
    reviewed_at: datetime | None
    created_at: datetime

    model_config = {"from_attributes": True}


class OcrIndicatorUpdateIn(BaseModel):
    """人工修正：raw_* 为现行报告值；reviewed=True 表示本行已对照原件确认。"""

    raw_name: str | None = None
    raw_value: str | None = None
    raw_unit: str | None = None
    raw_reference_range: str | None = None
    normalized_indicator_id: int | None = None
    reviewed: bool = False
