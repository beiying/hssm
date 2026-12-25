from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


# PRD 9.4 任务状态：expired 为枚举预留（超期策略待业务定义，本卡不实现自动转换）
STATUS_PENDING = "pending"
STATUS_RUNNING = "running"
STATUS_SUCCEEDED = "succeeded"
STATUS_FAILED = "failed"
STATUS_CANCELLED = "cancelled"
STATUS_EXPIRED = "expired"
# 进行中状态：同案例存在任一进行中任务时禁止再次 start
IN_FLIGHT_STATUSES = (STATUS_PENDING, STATUS_RUNNING)

# 任务类型：explanation=G6 旧解释任务（入口已退役，历史保留）；
# full_analysis=三引擎一次分析（State→Decision→Knowledge，唯一分析入口）
ANALYSIS_EXPLANATION = "explanation"
ANALYSIS_FULL = "full_analysis"

# full_analysis 阶段进度（stage 列；null=未开始）
STAGE_STATE = "state"
STAGE_DECISION = "decision"
STAGE_KNOWLEDGE = "knowledge"
STAGE_DONE = "done"

# 依据模式（Knowledge-evidence-mode 卡 A，迁移 0014）：任务执行时点生效的
# AI_EVIDENCE_MODE 快照——rule_corpus=规则语料全量装载 / knowledge_only=知识库依据
EVIDENCE_RULE_CORPUS = "rule_corpus"
EVIDENCE_KNOWLEDGE_ONLY = "knowledge_only"


class AiAnalysisTask(Base):
    """AI 异步分析任务（G6 → AI-triple-engine）：医生手动启动，一次分析 = 一条任务。

    记录触发人与模型版本（追溯）；rule_set_version / knowledge_version 为
    执行时点的规则与知识快照。演示 Provider（local_demo）下 is_demo=true，
    生产不可作为正式医学依据。

    full_analysis 扩展（D13 登记路径）：input_snapshot 输入全量快照、
    raw_state/raw_decision/raw_knowledge 三段原始输出（可回放不可复算）、
    score/score_formula_version 确定性评分（D15）、token_usage 用量、
    stage 三阶段进度；agent 逐轮轨迹独立落 ai_agent_steps 表。
    """

    __tablename__ = "ai_analysis_tasks"

    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("analysis_cases.id"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(String(20), default=STATUS_PENDING, index=True)
    model_version: Mapped[str] = mapped_column(String(60))
    triggered_by: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error: Mapped[str | None] = mapped_column(Text)
    rule_set_version: Mapped[str | None] = mapped_column(String(100))
    knowledge_version: Mapped[str | None] = mapped_column(String(200))
    # Admin-console：执行时点生效的 prompt 模板版本 {"system": int|None, "user": int|None}
    # （None=表无 active 行，Provider 回退代码内置模板）
    prompt_versions: Mapped[dict[str, Any] | None] = mapped_column(
        JSON, nullable=True
    )
    is_demo: Mapped[bool] = mapped_column(default=True)
    # ---- AI-triple-engine（迁移 0012）----
    analysis_type: Mapped[str] = mapped_column(
        String(20), default=ANALYSIS_EXPLANATION, index=True
    )
    input_snapshot: Mapped[dict[str, Any] | None] = mapped_column(
        JSON, nullable=True
    )
    raw_state: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    raw_decision: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    raw_knowledge: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    score: Mapped[int | None] = mapped_column(Integer)
    score_formula_version: Mapped[str | None] = mapped_column(String(30))
    token_usage: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    stage: Mapped[str | None] = mapped_column(String(20))
    # ---- Knowledge-evidence-mode（迁移 0014）----
    evidence_mode: Mapped[str] = mapped_column(
        String(20), nullable=False, default=EVIDENCE_RULE_CORPUS
    )
    # Admin-runtime-ai-settings（迁移 0021）：执行时点检索参数快照；存量行可空
    knowledge_top_k: Mapped[int | None] = mapped_column(Integer, nullable=True)
    knowledge_min_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
