"""State 相关 Pydantic 模型（G4）。"""
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.rules.engine import SYSTEM_LABELS, SYSTEMS
from app.schemas.citation import CitationSnapshotOut

StateLevel = Literal["stable", "subhealth", "risk", "imbalance"]


class StateExecutionBrief(BaseModel):
    id: int
    rule_set_version: str
    is_demo: bool
    calculated_by: int
    calculated_at: datetime


class StateCalculateOut(BaseModel):
    execution: StateExecutionBrief
    summary: dict[str, Any]
    systems: list["SystemStateOut"]


class CaseStateOut(BaseModel):
    case_id: int
    case_name: str
    calculated: bool
    is_demo: bool
    calculable_task_count: int
    latest_execution: StateExecutionBrief | None
    systems: list["SystemStateOut"]


class DoctorFinalIn(BaseModel):
    """医生最终结论：state 四级之一；reason 必填（PRD 8.2 覆盖留痕）。"""

    state: StateLevel
    reason: str = Field(min_length=1, max_length=2000)


class StateCitationOut(CitationSnapshotOut):
    """系统状态结论级引用快照（state_citations 表行；素材字段同 CitationSnapshotOut）。"""

    id: int
    state_result_id: int


class SystemStateOut(BaseModel):
    """单系统结果：算法侧与医生侧分存并列展示；trace 来自最新 execution。"""

    model_config = {"from_attributes": True}

    system: str
    system_name: str
    algorithm_state: str | None
    unassessed_reason: str | None
    # 结论来源（AI-triple-engine）：rule=规则引擎历史 / ai=full_analysis；无行=None
    source: str | None = None
    hit_rule_codes: list[str]
    inputs: list[dict[str, Any]]
    matched: list[dict[str, Any]]
    suppressed: list[dict[str, Any]]
    # 引用快照（Knowledge-evidence-mode 卡 A）：AI 行按 state_citations 表组装；规则期行 / 无引用为空
    citations: list[StateCitationOut] = Field(default_factory=list)
    doctor_final_state: str | None
    doctor_final_reason: str | None
    doctor_final_by: int | None
    doctor_final_at: datetime | None


def system_display_name(system: str) -> str:
    return SYSTEM_LABELS.get(system, system)


def is_valid_system(system: str) -> bool:
    return system in SYSTEMS
