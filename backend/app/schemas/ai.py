"""AI 分析相关 Pydantic 模型（G6）。

输出仅解释/引用/话术草稿字段——schema 不设计 State/风险等级/疾病概率/
禁忌等结论字段（这些归规则引擎 G4/G7），与 LLMProvider 输出白名单一致。
"""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.citation import CitationSnapshotOut

AiTaskStatus = Literal[
    "pending", "running", "succeeded", "failed", "cancelled", "expired"
]
# G10 增补 published（报告发布快照层，三级版本追溯）
AiVersionLayer = Literal["generated", "doctor_edited", "published"]
DoctorStatus = Literal["pending", "adopted", "queried"]
ExplanationDimension = Literal["clinical", "functional", "longevity"]
EvidenceStatus = Literal["supported", "insufficient"]


class AiTaskBrief(BaseModel):
    """任务概要：状态机字段 + 追溯快照（触发人/模型版本/规则与知识版本）。"""

    model_config = {"from_attributes": True}

    id: int
    case_id: int
    status: AiTaskStatus
    model_version: str
    triggered_by: int
    started_at: datetime | None
    finished_at: datetime | None
    error: str | None
    rule_set_version: str | None
    knowledge_version: str | None
    is_demo: bool
    # AI-triple-engine：任务类型（explanation 旧解释 / full_analysis 三引擎）、
    # 三阶段进度（state/decision/knowledge/done）、确定性评分（D15）
    analysis_type: str = "explanation"
    stage: str | None = None
    score: int | None = None
    score_formula_version: str | None = None
    # Knowledge-evidence-mode（卡 A）：任务执行时点的依据模式快照（历史任务恒 rule_corpus）
    evidence_mode: Literal["rule_corpus", "knowledge_only"] = "rule_corpus"
    # Admin-runtime-ai-settings：执行时点检索参数快照（存量任务可空）
    knowledge_top_k: int | None = None
    knowledge_min_score: float | None = None
    created_at: datetime


class AiCitationOut(CitationSnapshotOut):
    """结论级引用快照：全字段，chunk 后续替换不影响已生成引用。

    素材字段同 CitationSnapshotOut（Knowledge-evidence-mode 卡 A：状态 / 风险 / 解释
    三种表行引用统一继承，JSON 键序随之变为素材字段在前、id 与外键在后）。
    """

    id: int
    explanation_id: int


class AiExplanationOut(BaseModel):
    """一条三维解释 = 一个结论单元，引用绑定到这里。"""

    model_config = {"from_attributes": True}

    id: int
    version_id: int
    system: str
    system_name: str
    dimension: ExplanationDimension
    content: str
    evidence_status: EvidenceStatus
    is_demo: bool
    citations: list[AiCitationOut]


class AiVersionOut(BaseModel):
    """版本层：generated 原始层 / doctor_edited 医生编辑层（编辑链指针）。"""

    model_config = {"from_attributes": True}

    id: int
    task_id: int
    layer: AiVersionLayer
    parent_version_id: int | None
    doctor_status: DoctorStatus
    customer_draft: str | None
    edited_by: int | None
    edited_at: datetime | None
    edit_reason: str | None
    is_demo: bool
    created_at: datetime
    explanations: list[AiExplanationOut]


class CaseAiAnalysisOut(BaseModel):
    """案例 AI 分析总览：最新任务 + 当前生效版本 + 历史任务；未分析显式空态。"""

    case_id: int
    case_name: str
    analyzed: bool
    latest_task: AiTaskBrief | None
    current_version: AiVersionOut | None
    tasks: list[AiTaskBrief]


class ExplanationEditIn(BaseModel):
    """单条解释的医生改写：指向当前版本的解释条目。"""

    explanation_id: int
    content: str = Field(min_length=1, max_length=5000)


class DoctorReviewIn(BaseModel):
    """医生审核入参：reason 必填（留痕）；edit 携带解释与话术草稿修改。"""

    action: Literal["adopt", "query", "edit"]
    reason: str = Field(min_length=1, max_length=2000)
    edits: list[ExplanationEditIn] = Field(default_factory=list)
    customer_draft: str | None = Field(default=None, max_length=5000)
