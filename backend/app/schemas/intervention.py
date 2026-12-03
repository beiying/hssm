"""Intervention 相关 Pydantic 模型（G8）。"""
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.rules.intervention_engine import (
    CATEGORIES,
    CATEGORY_LABELS,
    EMPTY_REASONS,
    PRIORITY_LABELS,
)

from app.schemas.citation import CitationSnapshotOut

InterventionStatus = Literal["recommended", "no_recommendation"]
DoctorReviewStatus = Literal["adopted", "adjusted", "queried"]

# 商品映射空态说明（D08 未交付：零数据，映射不改变医学优先级）
PRODUCT_MAPPING_NOTE = (
    "商品/服务映射主数据未交付（D08）：当前为空表空态，属合法结果。"
    "映射仅可关联医生已确认的医学建议，不得反向改变医学优先级。"
)


class InterventionExecutionBrief(BaseModel):
    id: int
    rule_set_version: str
    is_demo: bool
    calculated_by: int
    calculated_at: datetime


class InterventionItemOut(BaseModel):
    """条目快照（引擎输出 + 确定性理由文案；剂量数字不入文案）。"""

    definition_code: str
    name: str
    category: str
    description: str
    priority_label: str
    require_review: bool
    rule_code: str
    rule_name: str
    rule_version: str
    matched_condition: dict[str, Any]
    matched_condition_text: str
    contraindication: dict[str, Any] | None
    contraindication_text: str | None
    reason: str


class InterventionCategoryOut(BaseModel):
    """单类结果：恒定五类之一；trace（禁忌过滤/冲突裁决）来自最新 execution。"""

    category: str
    category_name: str
    status: InterventionStatus | None
    # 结论来源（AI-triple-engine）：rule=规则引擎历史 / ai=full_analysis
    source: str | None = None
    empty_reason: str | None
    empty_reason_text: str | None
    items: list[InterventionItemOut]
    filtered: list[dict[str, Any]]
    conflict_suppressed: list[dict[str, Any]]
    # 类别级引用快照（Knowledge-evidence-mode 卡 A）：AI 行取 intervention_results.citations；
    # 规则期 / 无引用为空
    citations: list[CitationSnapshotOut] = Field(default_factory=list)
    hit_rule_codes: list[str]
    doctor_final_status: DoctorReviewStatus | None
    doctor_final_reason: str | None
    doctor_final_by: int | None
    doctor_final_at: datetime | None
    is_demo: bool


class ReviewRecommendationOut(BaseModel):
    """复查建议（周期为演示示意，复查规则库待 D07 交付）。"""

    code: str
    name: str
    priority_label: str
    period_demo: str
    related_ref: str
    rule_version: str
    is_demo: bool


class InterventionCalculateOut(BaseModel):
    execution: InterventionExecutionBrief
    summary: dict[str, Any]
    categories: list[InterventionCategoryOut]
    review_recommendations: list[ReviewRecommendationOut]
    product_services_count: int
    product_mappings: list[dict[str, Any]]
    product_mapping_note: str


class CaseInterventionsOut(BaseModel):
    case_id: int
    case_name: str
    calculated: bool
    is_demo: bool
    latest_execution: InterventionExecutionBrief | None
    categories: list[InterventionCategoryOut]
    review_recommendations: list[ReviewRecommendationOut]
    product_services_count: int
    product_mappings: list[dict[str, Any]]
    product_mapping_note: str


class DoctorReviewIn(BaseModel):
    """医生复核：status 三态；reason 必填（覆盖留痕）。"""

    status: DoctorReviewStatus
    reason: str = Field(min_length=1, max_length=2000)


def category_display_name(category: str) -> str:
    return CATEGORY_LABELS.get(category, category)


_ = (CATEGORIES, EMPTY_REASONS, PRIORITY_LABELS)  # 值域来源登记（引擎层定义）
