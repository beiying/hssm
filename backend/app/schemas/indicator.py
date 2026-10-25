from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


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


class OcrIndicatorBatchDeleteIn(BaseModel):
    """批量删除指标行：仅待校验态；全量校验属主后原子删除。"""

    row_ids: list[int]

    @field_validator("row_ids")
    @classmethod
    def _non_empty_and_unique(cls, v: list[int]) -> list[int]:
        if not v:
            raise ValueError("row_ids 不能为空")
        if len(set(v)) != len(v):
            raise ValueError("row_ids 不能有重复")
        return v


class OcrIndicatorBatchReviewIn(OcrIndicatorBatchDeleteIn):
    """批量确认指标行：校验规则与批量删除一致（非空、去重、属主原子）。"""


# ---------------------------------------------------------------- G9：异常指标标记


class BorderlineRuleOut(BaseModel):
    """临界派生规则说明（演示参数全链路可见，非医学结论）。"""

    ratio: float
    is_demo: bool
    note: str


class StateUsageOut(BaseModel):
    """该指标行参与的系统与命中规则码（只读引用最新 State execution 留痕）。"""

    system: str
    rule_codes: list[str]


class IndicatorMarkRowOut(BaseModel):
    id: int
    raw_name: str
    code: str | None
    standard_name: str | None
    raw_value: str | None
    raw_unit: str | None
    normalized_value: float | None
    normalized_unit: str | None
    reference_range: str | None
    confidence: float | None
    flag: str
    derived_mark: str
    doctor_mark: str | None
    doctor_note: str | None
    doctor_marked_by: int | None
    doctor_marked_by_name: str | None
    doctor_marked_at: datetime | None
    source_task_id: int
    source_file_name: str
    state_usage: list[StateUsageOut]


class CaseIndicatorsOut(BaseModel):
    case_id: int
    case_name: str
    borderline_rule: BorderlineRuleOut
    calculable_task_count: int
    pending_review_task_count: int
    state_calculated: bool
    summary: dict[str, int]
    rows: list[IndicatorMarkRowOut]


class DoctorMarkIn(BaseModel):
    mark: Literal["normal", "borderline", "abnormal"]
    note: str | None = Field(default=None, max_length=1000)
