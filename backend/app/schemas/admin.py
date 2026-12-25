"""Admin-console schemas：Prompt 模板 + 规则管理（知识导入随 ③ 节扩展）。"""
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.citation import DocKind


class PromptSummaryOut(BaseModel):
    key: str
    active_version: int | None
    is_demo: bool
    updated_at: datetime | None


class PromptVersionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    key: str
    version: int
    status: str
    is_demo: bool
    content: str
    created_by: int | None
    activated_by: int | None
    activated_at: datetime | None
    created_at: datetime


class PromptVersionIn(BaseModel):
    content: str


class PromptDryRunIn(BaseModel):
    case_id: int


# ---------------------------------------------------------------- 规则管理


class RuleConditionIn(BaseModel):
    """状态/风险规则条件（与引擎 RuleInput 同构）。"""

    indicator: str = Field(min_length=1, max_length=30)
    operator: str = Field(min_length=1, max_length=5)
    threshold: float


class StateRuleIn(BaseModel):
    code: str = Field(min_length=1, max_length=60)
    system: str = Field(min_length=1, max_length=20)
    name: str = Field(min_length=1, max_length=200)
    condition: RuleConditionIn
    action: str = Field(min_length=1, max_length=20)
    priority: int = 20
    exclusive_group: str | None = Field(default=None, max_length=60)


class RiskRuleIn(BaseModel):
    code: str = Field(min_length=1, max_length=60)
    definition: str = Field(min_length=1, max_length=60)  # 白名单类别 code
    name: str = Field(min_length=1, max_length=200)
    condition: RuleConditionIn
    action: str = Field(min_length=1, max_length=40)
    priority: int = 20
    exclusive_group: str | None = Field(default=None, max_length=60)


class InterventionRuleIn(BaseModel):
    code: str = Field(min_length=1, max_length=60)
    definition: str = Field(min_length=1, max_length=60)  # 干预条目 code
    name: str = Field(min_length=1, max_length=200)
    condition: dict[str, Any]  # 结构由引擎 _validate_condition 校验
    contraindication: dict[str, Any] | None = None
    priority_label: str = "recommended"
    require_review: bool = False
    conflicts: list[str] | None = None


# ---------------------------------------------------------------- 知识导入与转正


# 来源名称闭集（用户 2026-12-12 拍板：非必填 + 下拉选择）；非法值 422
SourceName = Literal["期刊", "论文", "中华医学会", "卫健委"]


class KnowledgeImportIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    source_name: SourceName | None = None
    version: str = Field(default="1", max_length=30)
    system: str | None = Field(default=None, max_length=20)
    # 文档类型（Knowledge-evidence-mode 卡 A）：文献（默认）/ 规则型三子类；非法值 422
    doc_kind: DocKind = "literature"
    text: str = Field(min_length=1)


class KnowledgePreviewIn(BaseModel):
    """分块预览入参（导入页右栏；与导入同口径校验，零写入）。"""

    text: str = Field(min_length=1)


class RuntimeAiSettingsIn(BaseModel):
    """管理台可改的分析依据三项；保存后下一次分析 / 检索生效。"""

    evidence_mode: Literal["rule_corpus", "knowledge_only"]
    knowledge_top_k: int = Field(ge=1, le=20)
    knowledge_min_score: float = Field(ge=0, le=1)


class ApprovalIn(BaseModel):
    """转正入参：凭证号必填（D 系列）；单向不可逆。"""

    evidence_ref: str = Field(min_length=1, max_length=200)
    note: str | None = Field(default=None, max_length=1000)
