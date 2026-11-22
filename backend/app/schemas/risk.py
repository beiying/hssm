"""Risk 相关 Pydantic 模型（G7）。"""
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.rules.engine import SYSTEM_LABELS
from app.rules.risk_engine import RISK_LEVELS, RISK_STATUSES

RiskStatus = Literal[
    "assessed",
    "evidence_insufficient",
    "unable_to_determine",
    "need_further_examination",
    "need_doctor_review",
]
RiskLevel = Literal["no_elevation", "low", "moderate", "high"]


class RiskExecutionBrief(BaseModel):
    id: int
    rule_set_version: str
    is_demo: bool
    calculated_by: int
    calculated_at: datetime


class RiskDefinitionOut(BaseModel):
    """白名单类别（GET 恒定返回全部生效类别，白名单外永不出现）。"""

    model_config = {"from_attributes": True}

    code: str
    name: str
    system: str
    system_name: str
    description: str
    version: str
    is_demo: bool


class RiskCitationOut(BaseModel):
    """结论级引用快照（全字段；chunk 后续替换不影响已生成引用）。"""

    model_config = {"from_attributes": True}

    id: int
    risk_result_id: int
    source_id: int
    document_id: int
    chunk_id: int
    title: str
    source_type: str
    version: str
    page: int
    section: str
    quote: str
    evidence_level: str
    is_demo: bool


class RiskResultOut(BaseModel):
    """单类别结果：算法侧与医生侧分存并列展示；trace 来自最新 execution。"""

    model_config = {"from_attributes": True}

    definition_code: str
    definition_name: str
    # 结论来源（AI-triple-engine）：rule=规则引擎历史 / ai=full_analysis
    source: str | None = None
    system: str
    system_name: str
    status: RiskStatus
    level: RiskLevel | None
    reject_reason: str | None
    explanation: str | None
    hit_rule_codes: list[str]
    inputs: list[dict[str, Any]]
    matched: list[dict[str, Any]]
    suppressed: list[dict[str, Any]]
    citations: list[RiskCitationOut]
    doctor_final_status: RiskStatus | None
    doctor_final_level: RiskLevel | None
    doctor_final_reason: str | None
    doctor_final_by: int | None
    doctor_final_at: datetime | None
    is_demo: bool


class RiskCalculateOut(BaseModel):
    execution: RiskExecutionBrief
    summary: dict[str, Any]
    results: list[RiskResultOut]


class CaseRiskOut(BaseModel):
    case_id: int
    case_name: str
    calculated: bool
    is_demo: bool
    latest_execution: RiskExecutionBrief | None
    definitions: list[RiskDefinitionOut]
    results: list[RiskResultOut]


class DoctorReviewIn(BaseModel):
    """医生复核：status 五态之一；status=assessed 时 level 必填、否则禁带。"""

    status: RiskStatus
    level: RiskLevel | None = None
    reason: str = Field(min_length=1, max_length=2000)


def risk_system_display_name(system: str) -> str:
    return SYSTEM_LABELS.get(system, system)


# 引用白名单断言用：响应中风险引用仅含快照素材字段，无任何医学结论字段
RISK_CITATION_FIELDS = frozenset(RiskCitationOut.model_fields)
_ = (RISK_STATUSES, RISK_LEVELS)  # 值域来源登记（引擎层定义）
