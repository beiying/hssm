"""AI 分析任务服务（G6）：门禁 → 上下文组装（G4 结果 + G5 检索）→
LLMProvider 解释 → 版本/解释/引用快照落库 → 医生审核两层版本。

任务状态机：pending → running → succeeded / failed；手动 cancelled；
expired 为枚举预留（PRD 9.4，超期策略待业务定义，本卡不自动转换）。
LLM 输出仅解释与表达：无 State/风险等级/疾病概率/禁忌等结论字段。
"""
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.local_demo import NERVE_SYSTEM, STATE_LABELS
from app.ai.provider import get_llm_provider
from app.audit import logger as audit
from app.knowledge.search_service import search_chunks
from app.models.ai_analysis_task import (
    STATUS_EXPIRED,  # noqa: F401  显式登记：枚举预留，见模块 docstring
    STATUS_FAILED,
    STATUS_PENDING,
    STATUS_RUNNING,
    STATUS_SUCCEEDED,
    STATUS_CANCELLED,
    ANALYSIS_FULL,
    AiAnalysisTask,
    IN_FLIGHT_STATUSES,
)
from app.models.ai_analysis_version import (
    DOCTOR_STATUS_ADOPTED,
    DOCTOR_STATUS_PENDING,
    DOCTOR_STATUS_QUERIED,
    LAYER_DOCTOR_EDITED,
    LAYER_GENERATED,
    AiAnalysisVersion,
)
from app.models.ai_explanation import AiExplanation
from app.models.analysis_case import AnalysisCase
from app.models.knowledge_citation import KnowledgeCitation
from app.models.state_rule_execution import StateRuleExecution
from app.models.system_state_result import SystemStateResult
from app.models.user import User
from app.rules.engine import SYSTEMS, SYSTEM_LABELS
from app.schemas.ai import (
    AiCitationOut,
    AiExplanationOut,
    AiTaskBrief,
    AiVersionOut,
    CaseAiAnalysisOut,
    DoctorReviewIn,
)

# 每系统检索证据条数上限（演示知识库 12 篇 / 48 chunk，全量扫描足够）
_TOP_K_PER_SYSTEM = 3


def _now() -> datetime:
    return datetime.now(UTC)


# ---------------------------------------------------------------- 任务生命周期


def get_task(db: Session, task_id: int) -> AiAnalysisTask | None:
    return db.get(AiAnalysisTask, task_id)


def start_full_analysis(
    db: Session, user: User, case: AnalysisCase
) -> AiAnalysisTask:
    """启动一次三引擎 AI 分析（AI-triple-engine 唯一分析入口）。

    门禁：指标校验完成（存在 calculable 任务）+ 无进行中任务；三段结论由
    LLM 自主推导（D13 登记路径），凭证齐前全链路演示态。
    """
    from app.services.state_service import _calculable_tasks

    if not _calculable_tasks(db, case.id):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "conflict",
                "message": "该AI分析下无可计算数据：请先上传报告并完成指标校验，"
                "再启动 AI 分析（或在 OCR 校验列表勾选参与分析的报告）",
            },
        )
    in_flight = db.scalar(
        select(AiAnalysisTask)
        .where(
            AiAnalysisTask.case_id == case.id,
            AiAnalysisTask.status.in_(IN_FLIGHT_STATUSES),
        )
        .limit(1)
    )
    if in_flight is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "conflict",
                "message": "该AI分析已有进行中的分析任务，请等待完成或取消后再重新分析",
            },
        )

    from app.ai.runner import get_full_analysis_runner

    runner = get_full_analysis_runner()
    task = AiAnalysisTask(
        case_id=case.id,
        status=STATUS_PENDING,
        model_version=runner.model_version,
        triggered_by=user.id,
        is_demo=runner.is_demo,
        analysis_type=ANALYSIS_FULL,
    )
    db.add(task)
    db.commit()
    db.refresh(task)
    dispatch(db, task)
    return task


def start_analysis(db: Session, user: User, case: AnalysisCase) -> AiAnalysisTask:
    """启动一次分析：门禁（有 State 结果、无进行中任务）→ 建任务 → 分发。"""
    execution = db.scalar(
        select(StateRuleExecution)
        .where(StateRuleExecution.case_id == case.id)
        .order_by(StateRuleExecution.id.desc())
        .limit(1)
    )
    if execution is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "conflict",
                "message": "该AI分析尚无状态计算结果：请先在「系统总览」执行状态计算，"
                "再启动 AI 分析",
            },
        )
    in_flight = db.scalar(
        select(AiAnalysisTask)
        .where(
            AiAnalysisTask.case_id == case.id,
            AiAnalysisTask.status.in_(IN_FLIGHT_STATUSES),
        )
        .limit(1)
    )
    if in_flight is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "conflict",
                "message": "该AI分析已有进行中的分析任务，请等待完成或取消后再重新分析",
            },
        )

    provider = get_llm_provider()
    task = AiAnalysisTask(
        case_id=case.id,
        status=STATUS_PENDING,
        model_version=provider.model_version,
        triggered_by=user.id,
        is_demo=provider.is_demo,
    )
    db.add(task)
    db.commit()
    db.refresh(task)
    dispatch(db, task)
    return task


def dispatch(db: Session, task: AiAnalysisTask) -> None:
    """按配置分发：queue 模式交 Dramatiq actor，inline 模式进程内直接执行。"""
    from app.core.config import get_settings

    if get_settings().ai_worker_mode == "inline":
        run_task(db, task)
        return
    from app.workers.ai_analysis import run_ai_analysis_task

    run_ai_analysis_task.send(task.id)


def retry_task(db: Session, task: AiAnalysisTask) -> AiAnalysisTask:
    """仅 failed 任务可重试：重置状态后重新分发（产物在同任务上重建）。"""
    if task.status != STATUS_FAILED:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"code": "conflict", "message": "仅分析失败的任务可以重试"},
        )
    task.status = STATUS_PENDING
    task.error = None
    task.started_at = None
    task.finished_at = None
    task.rule_set_version = None
    task.knowledge_version = None
    if task.analysis_type == ANALYSIS_FULL:
        # full_analysis 逐次尝试的轨迹/快照/评分整体重建（失败产物不留脏数据）
        from sqlalchemy import delete

        from app.models.ai_agent_step import AiAgentStep

        db.execute(delete(AiAgentStep).where(AiAgentStep.task_id == task.id))
        task.stage = None
        task.score = None
        task.score_formula_version = None
        task.token_usage = None
        task.input_snapshot = None
        task.raw_state = None
        task.raw_decision = None
        task.raw_knowledge = None
    db.commit()
    db.refresh(task)
    dispatch(db, task)
    db.refresh(task)
    return task


def cancel_task(db: Session, task: AiAnalysisTask) -> AiAnalysisTask:
    """仅进行中（pending/running）任务可取消；已完成的任务历史保留不撤回。"""
    if task.status not in (STATUS_PENDING, STATUS_RUNNING):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"code": "conflict", "message": "仅进行中的任务可以取消"},
        )
    task.status = STATUS_CANCELLED
    task.finished_at = _now()
    db.commit()
    db.refresh(task)
    return task


# ---------------------------------------------------------------- 执行（worker 与 inline 共用）


def run_task(db: Session, task: AiAnalysisTask) -> None:
    """执行一次分析。失败是合法终态：落 failed + error，不向上抛。

    按 analysis_type 分派：explanation=G6 旧解释链路（入口已退役；库内模板已退役，
    历史重试只用代码内置提示词）；full_analysis=三引擎编排（orchestrator，校验墙统一）。
    """
    if task.status != STATUS_PENDING:
        return  # 已被取消/重复投递：不执行
    task.status = STATUS_RUNNING
    task.started_at = _now()
    db.commit()

    if task.analysis_type == ANALYSIS_FULL:
        run_full_analysis_task(db, task)
        return
    provider = get_llm_provider()
    try:
        context = build_context(db, task)
        from app.services.prompt_service import load_active_prompts  # 局部导入避免环

        prompts, prompt_versions = load_active_prompts(db)
        result = provider.generate(context, **prompts)
        task.prompt_versions = prompt_versions
        _persist_result(db, task, result, rule_set_version=context["rule_set_version"])
        audit.record(
            db,
            event_type=audit.EVENT_AI_ANALYSIS_SUCCEEDED,
            user_id=task.triggered_by,
            entity_type="ai_analysis_task",
            entity_id=task.id,
            meta={
                "case_id": task.case_id,
                "model_version": provider.model_version,
                "prompt_versions": prompt_versions,
                "explanation_count": len(result["explanations"]),
            },
        )
    except Exception as exc:  # noqa: BLE001  任务级兜底：任何异常都转为 failed 终态
        task.status = STATUS_FAILED
        task.error = str(exc)[:2000]
        task.finished_at = _now()
        db.commit()
        audit.record(
            db,
            event_type=audit.EVENT_AI_ANALYSIS_FAILED,
            user_id=task.triggered_by,
            entity_type="ai_analysis_task",
            entity_id=task.id,
            meta={"case_id": task.case_id, "error": task.error},
        )


def run_full_analysis_task(db: Session, task: AiAnalysisTask) -> None:
    """full_analysis 执行入口：编排器异常统一转 failed 终态（沿 run_task 兜底）。"""
    from app.ai.orchestrator import run_full_analysis

    try:
        run_full_analysis(db, task)
        audit.record(
            db,
            event_type=audit.EVENT_AI_ANALYSIS_SUCCEEDED,
            user_id=task.triggered_by,
            entity_type="ai_analysis_task",
            entity_id=task.id,
            meta={
                "case_id": task.case_id,
                "analysis_type": task.analysis_type,
                "model_version": task.model_version,
                "prompt_versions": task.prompt_versions,
                "score": task.score,
                "score_formula_version": task.score_formula_version,
                "stage": task.stage,
            },
        )
    except Exception as exc:  # noqa: BLE001  任务级兜底：任何异常都转为 failed 终态
        task.status = STATUS_FAILED
        task.error = str(exc)[:2000]
        task.finished_at = _now()
        db.commit()
        audit.record(
            db,
            event_type=audit.EVENT_AI_ANALYSIS_FAILED,
            user_id=task.triggered_by,
            entity_type="ai_analysis_task",
            entity_id=task.id,
            meta={
                "case_id": task.case_id,
                "analysis_type": task.analysis_type,
                "error": task.error,
                "stage": task.stage,
            },
        )


def build_context(db: Session, task: AiAnalysisTask) -> dict[str, Any]:
    """组装案例上下文：G4 最新计算结果（含追溯）+ G5 按系统检索证据素材。

    只纳入已评估系统；nerve 为演示「证据不足」路径固定保留（不做检索）。
    """
    execution = db.scalar(
        select(StateRuleExecution)
        .where(StateRuleExecution.case_id == task.case_id)
        .order_by(StateRuleExecution.id.desc())
        .limit(1)
    )
    if execution is None:  # 门禁后理论不可达；防御性兜底
        raise RuntimeError(f"AI分析 {task.case_id} 缺少状态计算结果，无法组装 AI 上下文")

    results = {
        row.system: row
        for row in db.scalars(
            select(SystemStateResult).where(SystemStateResult.case_id == task.case_id)
        ).all()
    }
    trace = execution.trace or {}

    systems: list[dict[str, Any]] = []
    retrieval: dict[str, list[dict]] = {}
    for system in SYSTEMS:
        row = results.get(system)
        assessed = row is not None and row.algorithm_state is not None
        if not assessed and system != NERVE_SYSTEM:
            continue  # 未评估系统不入上下文：无依据不解释
        info: dict[str, Any] = {
            "system": system,
            "system_name": SYSTEM_LABELS.get(system, system),
            "state": row.algorithm_state if assessed else None,
            "state_label": STATE_LABELS.get(row.algorithm_state) if assessed else None,
            "hit_rules": (trace.get(system) or {}).get("matched", []),
            "indicators": (trace.get(system) or {}).get("inputs", []),
        }
        systems.append(info)
        if system == NERVE_SYSTEM or not assessed:
            continue  # 演示 insufficient 路径与未评估系统：不做检索
        query = " ".join(
            filter(
                None,
                [
                    info["system_name"],
                    info["state_label"] or "",
                    *[str(i.get("standard_name") or "") for i in info["indicators"]],
                    *[str(r.get("name") or "") for r in info["hit_rules"]],
                ],
            )
        )[:200]
        retrieval[system] = [
            item.model_dump() for item in search_chunks(db, query, _TOP_K_PER_SYSTEM, system)
        ]

    return {
        "case_id": task.case_id,
        "case_name": "",
        "rule_set_version": execution.rule_set_version,
        "systems": systems,
        "retrieval": retrieval,
    }


def _persist_result(
    db: Session, task: AiAnalysisTask, result: dict, rule_set_version: str | None
) -> AiAnalysisVersion:
    """generated 版本层 + 解释 + 引用快照一次性落库；任务转 succeeded。

    is_demo 诚实口径：真实 Provider（is_demo=False）但引用知识为演示 chunk 时，
    任务/版本仍标演示态——演示标注由引用数据的 is_demo 决定，与接入真实 LLM 无关。
    """
    knowledge_demo = any(
        cite.get("is_demo")
        for exp in result["explanations"]
        for cite in exp.get("citations", [])
    )
    task.is_demo = bool(task.is_demo or knowledge_demo)
    version = AiAnalysisVersion(
        task_id=task.id,
        layer=LAYER_GENERATED,
        customer_draft=result["customer_draft"],
        doctor_status=DOCTOR_STATUS_PENDING,
        is_demo=task.is_demo,
    )
    db.add(version)
    db.flush()

    versions_used: set[str] = set()
    for exp in result["explanations"]:
        row = AiExplanation(
            version_id=version.id,
            system=exp["system"],
            dimension=exp["dimension"],
            content=exp["content"],
            evidence_status=exp["evidence_status"],
            is_demo=task.is_demo,
        )
        db.add(row)
        db.flush()
        for cite in exp["citations"]:
            versions_used.add(str(cite["version"]))
            db.add(KnowledgeCitation(explanation_id=row.id, **cite))

    task.rule_set_version = str(rule_set_version) if rule_set_version else None
    task.knowledge_version = (
        ",".join(sorted(versions_used)) if versions_used else "none"
    )
    task.status = STATUS_SUCCEEDED
    task.finished_at = _now()
    task.error = None
    db.commit()
    db.refresh(version)
    return version


# ---------------------------------------------------------------- 医生审核（两层版本）


def doctor_review(
    db: Session, user: User, task: AiAnalysisTask, payload: DoctorReviewIn
) -> AiAnalysisVersion:
    """医生审核：采纳/存疑更新当前层状态；编辑生成 doctor_edited 新层快照。

    原始 generated 层逐字不可变；每次编辑的动作、人、时间、原因全留痕。
    """
    if task.status != STATUS_SUCCEEDED:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"code": "conflict", "message": "任务未成功完成，无法进行医生审核"},
        )
    current = _latest_version(db, task.id)
    if current is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"code": "conflict", "message": "任务无结果版本，无法审核"},
        )

    if payload.action in ("adopt", "query"):
        current.doctor_status = (
            DOCTOR_STATUS_ADOPTED if payload.action == "adopt" else DOCTOR_STATUS_QUERIED
        )
        current.edited_by = user.id
        current.edited_at = _now()
        current.edit_reason = payload.reason
        db.commit()
        db.refresh(current)
        return current

    # action == "edit"：新版本层 = 当前层全量快照 + 应用编辑
    current_rows = list(
        db.scalars(
            select(AiExplanation)
            .where(AiExplanation.version_id == current.id)
            .order_by(AiExplanation.id)
        ).all()
    )
    row_ids = {row.id for row in current_rows}
    for edit in payload.edits:
        if edit.explanation_id not in row_ids:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail={
                    "code": "validation_error",
                    "message": f"解释条目 {edit.explanation_id} 不属于当前版本",
                },
            )
    edited_content = {e.explanation_id: e.content for e in payload.edits}
    citations_by_exp = _citations_by_explanation(db, [r.id for r in current_rows])

    new_version = AiAnalysisVersion(
        task_id=task.id,
        layer=LAYER_DOCTOR_EDITED,
        parent_version_id=current.id,
        customer_draft=payload.customer_draft
        if payload.customer_draft is not None
        else current.customer_draft,
        doctor_status=DOCTOR_STATUS_PENDING,
        edited_by=user.id,
        edited_at=_now(),
        edit_reason=payload.reason,
        is_demo=current.is_demo,
    )
    db.add(new_version)
    db.flush()
    for row in current_rows:
        new_exp = AiExplanation(
            version_id=new_version.id,
            system=row.system,
            dimension=row.dimension,
            content=edited_content.get(row.id, row.content),
            evidence_status=row.evidence_status,
            is_demo=row.is_demo,
        )
        db.add(new_exp)
        db.flush()
        for cite in citations_by_exp.get(row.id, []):
            db.add(
                KnowledgeCitation(
                    explanation_id=new_exp.id,
                    source_id=cite.source_id,
                    document_id=cite.document_id,
                    chunk_id=cite.chunk_id,
                    title=cite.title,
                    version=cite.version,
                    page=cite.page,
                    section=cite.section,
                    quote=cite.quote,
                    is_demo=cite.is_demo,
                )
            )
    db.commit()
    db.refresh(new_version)
    return new_version


# ---------------------------------------------------------------- 查询与序列化


def _latest_version(db: Session, task_id: int) -> AiAnalysisVersion | None:
    return db.scalar(
        select(AiAnalysisVersion)
        .where(AiAnalysisVersion.task_id == task_id)
        .order_by(AiAnalysisVersion.id.desc())
        .limit(1)
    )


def _citations_by_explanation(
    db: Session, explanation_ids: list[int]
) -> dict[int, list[KnowledgeCitation]]:
    if not explanation_ids:
        return {}
    rows = db.scalars(
        select(KnowledgeCitation)
        .where(KnowledgeCitation.explanation_id.in_(explanation_ids))
        .order_by(KnowledgeCitation.id)
    ).all()
    grouped: dict[int, list[KnowledgeCitation]] = {}
    for cite in rows:
        grouped.setdefault(cite.explanation_id, []).append(cite)
    return grouped


def _task_brief(task: AiAnalysisTask) -> AiTaskBrief:
    return AiTaskBrief(
        id=task.id,
        case_id=task.case_id,
        status=task.status,
        model_version=task.model_version,
        triggered_by=task.triggered_by,
        started_at=task.started_at,
        finished_at=task.finished_at,
        error=task.error,
        rule_set_version=task.rule_set_version,
        knowledge_version=task.knowledge_version,
        is_demo=task.is_demo,
        analysis_type=task.analysis_type,
        stage=task.stage,
        score=task.score,
        score_formula_version=task.score_formula_version,
        # 任务执行时点的依据模式（Knowledge-evidence-mode 卡 A；显式传入，默认值会掩盖真实值）
        evidence_mode=task.evidence_mode,
        knowledge_top_k=task.knowledge_top_k,
        knowledge_min_score=task.knowledge_min_score,
        created_at=task.created_at,
    )


def _version_out(db: Session, version: AiAnalysisVersion) -> AiVersionOut:
    rows = list(
        db.scalars(
            select(AiExplanation)
            .where(AiExplanation.version_id == version.id)
            .order_by(AiExplanation.id)
        ).all()
    )
    citations = _citations_by_explanation(db, [r.id for r in rows])
    return AiVersionOut(
        id=version.id,
        task_id=version.task_id,
        layer=version.layer,
        parent_version_id=version.parent_version_id,
        doctor_status=version.doctor_status,
        customer_draft=version.customer_draft,
        edited_by=version.edited_by,
        edited_at=version.edited_at,
        edit_reason=version.edit_reason,
        is_demo=version.is_demo,
        created_at=version.created_at,
        explanations=[
            AiExplanationOut(
                id=row.id,
                version_id=row.version_id,
                system=row.system,
                system_name=SYSTEM_LABELS.get(row.system, row.system),
                dimension=row.dimension,
                content=row.content,
                evidence_status=row.evidence_status,
                is_demo=row.is_demo,
                citations=[
                    AiCitationOut.model_validate(cite, from_attributes=True)
                    for cite in citations.get(row.id, [])
                ],
            )
            for row in rows
        ],
    )


def get_case_analysis(db: Session, case: AnalysisCase) -> CaseAiAnalysisOut:
    """最新任务 + 当前生效版本（最新任务的最新层）+ 历史任务列表；未分析显式空态。"""
    tasks = list(
        db.scalars(
            select(AiAnalysisTask)
            .where(AiAnalysisTask.case_id == case.id)
            .order_by(AiAnalysisTask.id.desc())
        ).all()
    )
    latest = tasks[0] if tasks else None
    current_version = None
    if latest is not None:
        version = _latest_version(db, latest.id)
        if version is not None:
            current_version = _version_out(db, version)
    return CaseAiAnalysisOut(
        case_id=case.id,
        case_name=case.name,
        analyzed=latest is not None,
        latest_task=_task_brief(latest) if latest is not None else None,
        current_version=current_version,
        tasks=[_task_brief(t) for t in tasks],
    )
