"""State 计算服务（G4）：组装输入 → 纯函数引擎 → 留痕与结果落库。

结构化结论只由「标准化指标 + 规则 + 引擎」产生；LLM 不参与。
D04 未交付：当前规则全部 is_demo，任何输出均为演示驱动数据。
"""
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.analysis_case import AnalysisCase
from app.models.ocr_indicator import OcrIndicator
from app.models.ocr_task import OcrTask, STATUS_CALCULABLE
from app.models.report_file import ReportFile
from app.models.state_citation import StateCitation
from app.models.state_rule import StateRule
from app.models.state_rule_execution import StateRuleExecution
from app.models.system_state_result import SOURCE_AI, SystemStateResult
from app.models.user import User
from app.rules import engine
from app.rules.engine import Observation, RuleInput, SystemEvaluation, SYSTEMS
from app.schemas.state import (
    CaseStateOut,
    StateCalculateOut,
    StateExecutionBrief,
    SystemStateOut,
    is_valid_system,
    system_display_name,
)

RULE_STATUS_ACTIVE = "active"


# ---------------------------------------------------------------- 输入组装


def _calculable_tasks(db: Session, case_id: int) -> list[OcrTask]:
    return list(
        db.scalars(
            select(OcrTask)
            .join(ReportFile, OcrTask.file_id == ReportFile.id)
            .where(
                ReportFile.analysis_case_id == case_id,
                OcrTask.status == STATUS_CALCULABLE,
                # 勾选参与 AI 分析（用户 2026-12-04）：取消勾选的报告全链路不参与
                OcrTask.selected_for_analysis.is_(True),
            )
        ).all()
    )


def _build_observations(db: Session, case_id: int) -> list[Observation]:
    """全部 calculable 任务的标准化指标行（有效映射 + 可解析数值）。"""
    rows = db.execute(
        select(OcrIndicator, OcrTask)
        .join(OcrTask, OcrIndicator.ocr_task_id == OcrTask.id)
        .join(ReportFile, OcrTask.file_id == ReportFile.id)
        .where(
            ReportFile.analysis_case_id == case_id,
            OcrTask.status == STATUS_CALCULABLE,
            OcrIndicator.normalized_indicator_id.is_not(None),
            OcrIndicator.normalized_value.is_not(None),
        )
        .order_by(OcrIndicator.id)
    ).all()
    return [
        Observation(
            code=row.dictionary.code,
            standard_name=row.dictionary.standard_name,
            value=row.normalized_value,
            unit=row.normalized_unit or row.dictionary.standard_unit,
            source={
                "task_id": task.id,
                "row_id": row.id,
                "raw_name": row.raw_name,
                "raw_value": row.raw_value,
                "raw_unit": row.raw_unit,
            },
        )
        for row, task in rows
    ]


def _load_rule_rows(db: Session) -> list[StateRule]:
    return list(
        db.scalars(
            select(StateRule).where(StateRule.status == RULE_STATUS_ACTIVE)
        ).all()
    )


def _to_rule_inputs(rows: list[StateRule]) -> list[RuleInput]:
    """DB 规则行 → 引擎纯输入（规则内容与执行引擎分离）。"""
    result = []
    for r in rows:
        cond = r.condition or {}
        result.append(
            RuleInput(
                code=r.code,
                system=r.system,
                name=r.name,
                indicator=str(cond.get("indicator", "")),
                operator=str(cond.get("operator", "")),
                threshold=float(cond.get("threshold", 0)),
                action=r.action,
                priority=r.priority,
                exclusive_group=r.exclusive_group,
                version=r.version,
            )
        )
    return result


# ---------------------------------------------------------------- 结果序列化


def _serialize_evaluation(ev: SystemEvaluation) -> dict[str, Any]:
    return {
        "inputs": ev.inputs,
        "matched": ev.matched,
        "suppressed": ev.suppressed,
        "hit_rule_codes": ev.hit_rule_codes,
        "state": ev.state,
        "unassessed_reason": ev.unassessed_reason,
    }


def _system_out(
    system: str,
    result: SystemStateResult | None,
    trace: dict[str, Any] | None,
    citations: list | None = None,
) -> SystemStateOut:
    trace = trace or {}
    return SystemStateOut(
        system=system,
        system_name=system_display_name(system),
        algorithm_state=result.algorithm_state if result is not None else None,
        unassessed_reason=result.unassessed_reason if result is not None else None,
        hit_rule_codes=(result.hit_rule_codes if result is not None else []),
        source=result.source if result is not None else None,
        inputs=trace.get("inputs", []),
        matched=trace.get("matched", []),
        suppressed=trace.get("suppressed", []),
        # 引用快照（Knowledge-evidence-mode）：AI 行的 state_citations（含 kind）；规则期 / 无引用为空
        citations=citations or [],
        doctor_final_state=result.doctor_final_state if result is not None else None,
        doctor_final_reason=result.doctor_final_reason if result is not None else None,
        doctor_final_by=result.doctor_final_by if result is not None else None,
        doctor_final_at=result.doctor_final_at if result is not None else None,
    )


# ---------------------------------------------------------------- 核心流程


def calculate_case_state(
    db: Session, user: User, case: AnalysisCase
) -> StateCalculateOut:
    """执行一次 State 计算：新 execution 全留痕，algorithm 侧刷新、医生侧保留。"""
    tasks = _calculable_tasks(db, case.id)
    if not tasks:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "conflict",
                "message": "该AI分析下无可计算数据：请先上传报告并完成 OCR 校验（确认后存在有效映射的任务才可计算），或在 OCR 校验列表勾选参与分析的报告",
            },
        )

    observations = _build_observations(db, case.id)
    rule_rows = _load_rule_rows(db)
    rules = _to_rule_inputs(rule_rows)
    evaluation = engine.evaluate(observations, rules)

    rule_versions = sorted({r.version for r in rule_rows})
    is_demo = all(r.is_demo for r in rule_rows) if rule_rows else True  # 无规则不产生结论
    execution = StateRuleExecution(
        case_id=case.id,
        rule_set_version=",".join(rule_versions) if rule_versions else "none",
        input_snapshot=[
            {
                "code": o.code,
                "standard_name": o.standard_name,
                "value": o.value,
                "unit": o.unit,
                "source": o.source,
            }
            for o in observations
        ],
        trace={
            system: _serialize_evaluation(ev) for system, ev in evaluation.items()
        },
        result_summary=engine.summarize(evaluation),
        is_demo=is_demo,
        calculated_by=user.id,
        calculated_at=datetime.now(UTC),
    )
    db.add(execution)
    db.flush()  # 取 execution.id 供结果行回指

    existing = {
        row.system: row
        for row in db.scalars(
            select(SystemStateResult).where(SystemStateResult.case_id == case.id)
        ).all()
    }
    rows_by_system: dict[str, SystemStateResult] = {}
    for system in SYSTEMS:
        ev = evaluation[system]
        row = existing.get(system)
        if row is None:
            row = SystemStateResult(case_id=case.id, system=system, hit_rule_codes=[])
            db.add(row)
        # 仅刷新算法侧；doctor_final_* 分存不覆盖
        row.algorithm_state = ev.state
        row.unassessed_reason = ev.unassessed_reason
        row.hit_rule_codes = ev.hit_rule_codes
        row.execution_id = execution.id
        rows_by_system[system] = row

    db.commit()
    db.refresh(execution)

    return StateCalculateOut(
        execution=StateExecutionBrief(
            id=execution.id,
            rule_set_version=execution.rule_set_version,
            is_demo=execution.is_demo,
            calculated_by=execution.calculated_by,
            calculated_at=execution.calculated_at,
        ),
        summary=execution.result_summary,
        systems=[
            _system_out(system, rows_by_system[system], execution.trace[system])
            for system in SYSTEMS
        ],
    )


def get_case_state(db: Session, case: AnalysisCase) -> CaseStateOut:
    """最新系统结果 + 最新 execution 追溯；未计算时返回显式空态。

    calculated 判据（AI-triple-engine）：规则 execution 或 AI 结果行（source='ai'）
    任一存在即已算；is_demo 以最新写入方（AI 行优先）为准。
    """
    execution = db.scalar(
        select(StateRuleExecution)
        .where(StateRuleExecution.case_id == case.id)
        .order_by(StateRuleExecution.id.desc())
        .limit(1)
    )
    results = {
        row.system: row
        for row in db.scalars(
            select(SystemStateResult).where(SystemStateResult.case_id == case.id)
        ).all()
    }
    ai_rows = [r for r in results.values() if r.source == SOURCE_AI]
    trace = execution.trace if execution is not None else {}
    # AI 行引用快照（state_citations，按结果行分组；id 序 = 编号序）
    citations_by_result: dict[int, list] = {}
    for cite in db.scalars(
        select(StateCitation)
        .join(SystemStateResult, StateCitation.state_result_id == SystemStateResult.id)
        .where(SystemStateResult.case_id == case.id)
        .order_by(StateCitation.id)
    ).all():
        citations_by_result.setdefault(cite.state_result_id, []).append(cite)
    return CaseStateOut(
        case_id=case.id,
        case_name=case.name,
        calculated=execution is not None or bool(ai_rows),
        is_demo=(
            ai_rows[0].is_demo
            if ai_rows
            else (execution.is_demo if execution is not None else True)
        ),
        calculable_task_count=len(_calculable_tasks(db, case.id)),
        latest_execution=(
            StateExecutionBrief(
                id=execution.id,
                rule_set_version=execution.rule_set_version,
                is_demo=execution.is_demo,
                calculated_by=execution.calculated_by,
                calculated_at=execution.calculated_at,
            )
            if execution is not None
            else None
        ),
        systems=[
            _system_out(
                system, results.get(system), trace.get(system),
                citations=citations_by_result.get(results[system].id) if system in results else None,
            )
            for system in SYSTEMS
        ],
    )


def set_doctor_final(
    db: Session,
    user: User,
    case: AnalysisCase,
    system: str,
    state: str,
    reason: str,
) -> SystemStateOut:
    """写入/更新医生最终结论：保留算法结果与既有追溯，仅落 doctor_final_*。"""
    if not is_valid_system(system):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={
                "code": "validation_error",
                "message": f"未知系统：{system}（合法值：{','.join(SYSTEMS)}）",
            },
        )
    row = db.scalar(
        select(SystemStateResult).where(
            SystemStateResult.case_id == case.id, SystemStateResult.system == system
        )
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "conflict",
                "message": "该AI分析尚未执行状态计算，请先计算后再填写医生最终结论",
            },
        )

    row.doctor_final_state = state
    row.doctor_final_reason = reason
    row.doctor_final_by = user.id
    row.doctor_final_at = datetime.now(UTC)
    db.commit()
    db.refresh(row)

    execution = db.get(StateRuleExecution, row.execution_id)
    trace = (execution.trace or {}).get(system) if execution is not None else None
    return _system_out(system, row, trace)
