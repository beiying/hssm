"""Risk 计算服务（G7）：门禁（先有 State 结果）→ 输入组装（复用 G4）→
纯函数引擎 → 确定性模板说明 + G5 引用快照 → 留痕与结果落库。

等级仅由规则引擎产生（结构化结论不由 LLM 生成）；说明为确定性模板组装，
零 LLM、零外部网络调用；医生复核与算法结果分存、互不覆盖。
D06 未交付：白名单与规则全部 is_demo，任何输出均为演示驱动数据。
"""
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.knowledge.search_service import search_chunks
from app.models.analysis_case import AnalysisCase
from app.models.risk_citation import RiskCitation
from app.models.risk_definition import RiskDefinition
from app.models.risk_result import SOURCE_AI, RiskResult
from app.models.risk_rule import RiskRule
from app.models.risk_rule_execution import RiskRuleExecution
from app.models.state_rule_execution import StateRuleExecution
from app.models.user import User
from app.rules import risk_engine
from app.rules import risk_templates
from app.rules.engine import SYSTEM_LABELS
from app.rules.risk_engine import (
    STATUS_ASSESSED,
    RiskDefinition as RiskDefinitionInput,
    RiskRule as RiskRuleInput,
)
from app.schemas.risk import (
    CaseRiskOut,
    DoctorReviewIn,
    RiskCalculateOut,
    RiskCitationOut,
    RiskDefinitionOut,
    RiskExecutionBrief,
    RiskResultOut,
    risk_system_display_name,
)
from app.services.state_service import _build_observations  # 复用 G4 输入组装

DEF_STATUS_ACTIVE = "active"
RULE_STATUS_ACTIVE = "active"
# 每类别检索证据条数上限（演示知识库 12 篇 / 48 chunk，全量扫描足够）
_TOP_K_PER_DEFINITION = 3


# ---------------------------------------------------------------- 输入组装


def _load_definitions(db: Session) -> list[RiskDefinition]:
    return list(
        db.scalars(
            select(RiskDefinition)
            .where(RiskDefinition.status == DEF_STATUS_ACTIVE)
            .order_by(RiskDefinition.id)
        ).all()
    )


def _load_rules(db: Session) -> list[tuple[RiskRule, RiskDefinition]]:
    """生效规则 + 所属类别（同一查询内取 definition code 供引擎输入）。"""
    return list(
        db.execute(
            select(RiskRule, RiskDefinition)
            .join(RiskDefinition, RiskRule.definition_id == RiskDefinition.id)
            .where(
                RiskRule.status == RULE_STATUS_ACTIVE,
                RiskDefinition.status == DEF_STATUS_ACTIVE,
            )
            .order_by(RiskRule.id)
        ).all()
    )


def _to_engine_inputs(
    def_rows: list[RiskDefinition], rule_rows: list[tuple[RiskRule, RiskDefinition]]
) -> tuple[list[RiskDefinitionInput], list[RiskRuleInput]]:
    """DB 行 → 引擎纯输入（规则内容与执行引擎分离，沿 G4 模式）。"""
    definitions = [
        RiskDefinitionInput(
            code=d.code, name=d.name, system=d.system,
            description=d.description, version=d.version,
        )
        for d in def_rows
    ]
    rules = []
    for r, d in rule_rows:
        cond = r.condition or {}
        rules.append(
            RiskRuleInput(
                code=r.code,
                definition_code=d.code,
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
    return definitions, rules


def _retrieval_query(evaluation: risk_engine.RiskEvaluation, definition: RiskDefinitionInput) -> str:
    """检索词 = 类别名 + 系统名 + 指标名 + 命中规则名（沿 G6 组装口径）。"""
    parts = [
        definition.name,
        SYSTEM_LABELS.get(definition.system, definition.system),
        *[str(i.get("standard_name") or "") for i in evaluation.inputs],
        *[str(m.get("name") or "") for m in evaluation.matched],
    ]
    return " ".join(filter(None, parts))[:200]


def _serialize_evaluation(ev: risk_engine.RiskEvaluation) -> dict[str, Any]:
    return {
        "inputs": ev.inputs,
        "matched": ev.matched,
        "suppressed": ev.suppressed,
        "hit_rule_codes": ev.hit_rule_codes,
        "status": ev.status,
        "level": ev.level,
        "reject_reason": ev.reject_reason,
    }


# ---------------------------------------------------------------- 核心流程


def calculate_case_risk(
    db: Session, user: User, case: AnalysisCase
) -> RiskCalculateOut:
    """执行一次风险计算：门禁→引擎→模板+引用→新 execution 全留痕，
    结果刷新 algorithm 侧、医生侧保留；引用按本次执行快照整体重建。"""
    state_execution = db.scalar(
        select(StateRuleExecution)
        .where(StateRuleExecution.case_id == case.id)
        .order_by(StateRuleExecution.id.desc())
        .limit(1)
    )
    if state_execution is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "conflict",
                "message": "该AI分析尚无状态计算结果：请先在「系统总览」执行状态计算，"
                "再计算疾病风险",
            },
        )

    observations = _build_observations(db, case.id)
    def_rows = _load_definitions(db)
    rule_rows = _load_rules(db)
    definitions, rules = _to_engine_inputs(def_rows, rule_rows)
    evaluation = risk_engine.evaluate_risk(observations, definitions, rules)

    is_demo = all(d.is_demo for d in def_rows) and all(
        r.is_demo for r, _ in rule_rows
    )
    versions = sorted(
        {d.version for d in def_rows} | {r.version for r, _ in rule_rows}
    )
    execution = RiskRuleExecution(
        case_id=case.id,
        rule_set_version=",".join(versions) if versions else "none",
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
            code: _serialize_evaluation(ev) for code, ev in evaluation.items()
        },
        result_summary=risk_engine.summarize(evaluation),
        is_demo=is_demo,
        calculated_by=user.id,
        calculated_at=datetime.now(UTC),
    )
    db.add(execution)
    db.flush()  # 取 execution.id 供结果行回指

    existing = {
        row.definition_id: row
        for row in db.scalars(
            select(RiskResult).where(RiskResult.case_id == case.id)
        ).all()
    }
    def_by_code = {d.code: d for d in def_rows}
    result_rows: list[tuple[RiskResult, RiskDefinition]] = []
    for definition in definitions:
        ev = evaluation[definition.code]
        citations: list[dict[str, Any]] = []
        if ev.status == STATUS_ASSESSED:
            hits = search_chunks(
                db,
                _retrieval_query(ev, definition),
                _TOP_K_PER_DEFINITION,
                definition.system,
            )
            citations = [
                {
                    "source_id": h.document_id,
                    "document_id": h.document_id,
                    "chunk_id": h.chunk_id,
                    "title": h.title,
                    "source_type": h.source_type,
                    "version": h.version,
                    "page": h.page,
                    "section": h.section,
                    "quote": h.content,
                    "evidence_level": h.evidence_level,
                    "is_demo": h.is_demo,
                }
                for h in hits
            ]
        explanation = risk_templates.render_explanation(
            ev, definition, [c["title"] for c in citations]
        )

        def_row = def_by_code[definition.code]
        row = existing.get(def_row.id)
        if row is None:
            row = RiskResult(case_id=case.id, definition_id=def_row.id,
                             hit_rule_codes=[])
            db.add(row)
        # 仅刷新算法侧；doctor_final_* 分存不覆盖
        row.status = ev.status
        row.level = ev.level
        row.reject_reason = ev.reject_reason
        row.explanation = explanation
        row.hit_rule_codes = ev.hit_rule_codes
        row.execution_id = execution.id
        row.is_demo = is_demo
        db.flush()
        result_rows.append((row, def_row))

        # 引用按本次执行快照重建（快照字段独立于知识表，追溯不受影响）
        db.execute(
            delete(RiskCitation).where(RiskCitation.risk_result_id == row.id)
        )
        for cite in citations:
            db.add(RiskCitation(risk_result_id=row.id, **cite))

    db.commit()
    db.refresh(execution)

    return RiskCalculateOut(
        execution=_execution_brief(execution),
        summary=execution.result_summary,
        results=[
            _result_out(
                row,
                def_row,
                evaluation[def_row.code],
                _citations_of(db, row.id),
            )
            for row, def_row in result_rows
        ],
    )


def get_case_risk(db: Session, case: AnalysisCase) -> CaseRiskOut:
    """白名单恒定类别 + 最新结果与引用 + 最新 execution 追溯；未计算显式空态。

    calculated 判据（AI-triple-engine）：规则 execution 或 AI 结果行任一存在。
    """
    execution = db.scalar(
        select(RiskRuleExecution)
        .where(RiskRuleExecution.case_id == case.id)
        .order_by(RiskRuleExecution.id.desc())
        .limit(1)
    )
    def_rows = _load_definitions(db)
    results = {
        row.definition_id: row
        for row in db.scalars(
            select(RiskResult).where(RiskResult.case_id == case.id)
        ).all()
    }
    ai_rows = [r for r in results.values() if r.source == SOURCE_AI]
    citations_by_result = _citations_by_result(
        db, [r.id for r in results.values()]
    )

    outs: list[RiskResultOut] = []
    for def_row in def_rows:
        row = results.get(def_row.id)
        if row is None:
            continue  # 未计算过的类别不出现（空态由 calculated=False 表达）
        trace = (execution.trace or {}).get(def_row.code) if execution else None
        outs.append(
            _result_out(
                row, def_row,
                risk_engine.RiskEvaluation(
                    definition_code=def_row.code,
                    **{
                        k: (trace or {}).get(k, [])
                        for k in ("inputs", "matched", "suppressed",
                                  "hit_rule_codes")
                    },
                ),
                citations_by_result.get(row.id, []),
            )
        )
    return CaseRiskOut(
        case_id=case.id,
        case_name=case.name,
        calculated=execution is not None or bool(ai_rows),
        is_demo=(
            ai_rows[0].is_demo
            if ai_rows
            else (execution.is_demo if execution is not None else True)
        ),
        latest_execution=_execution_brief(execution) if execution else None,
        definitions=[
            RiskDefinitionOut(
                code=d.code,
                name=d.name,
                system=d.system,
                system_name=risk_system_display_name(d.system),
                description=d.description,
                version=d.version,
                is_demo=d.is_demo,
            )
            for d in def_rows
        ],
        results=outs,
    )


def doctor_review_risk(
    db: Session,
    user: User,
    case: AnalysisCase,
    code: str,
    payload: DoctorReviewIn,
) -> RiskResultOut:
    """写入/更新医生复核结论：保留算法结果与既有追溯，仅落 doctor_final_*。"""
    def_row = db.scalar(
        select(RiskDefinition).where(
            RiskDefinition.code == code,
            RiskDefinition.status == DEF_STATUS_ACTIVE,
        )
    )
    if def_row is None:
        whitelist = ", ".join(d.code for d in _load_definitions(db))
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={
                "code": "validation_error",
                "message": f"未知风险类别：{code}（白名单：{whitelist}）",
            },
        )
    if payload.status == STATUS_ASSESSED and payload.level is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={
                "code": "validation_error",
                "message": "status=assessed 时必须提供 level"
                "（no_elevation/low/moderate/high）",
            },
        )
    if payload.status != STATUS_ASSESSED and payload.level is not None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={
                "code": "validation_error",
                "message": "拒答态不携带 level（无等级输出）",
            },
        )

    row = db.scalar(
        select(RiskResult).where(
            RiskResult.case_id == case.id,
            RiskResult.definition_id == def_row.id,
        )
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "conflict",
                "message": "该AI分析尚未执行风险计算，请先计算后再填写医生复核结论",
            },
        )

    row.doctor_final_status = payload.status
    row.doctor_final_level = payload.level
    row.doctor_final_reason = payload.reason.strip()
    row.doctor_final_by = user.id
    row.doctor_final_at = datetime.now(UTC)
    db.commit()
    db.refresh(row)

    execution = db.get(RiskRuleExecution, row.execution_id)
    trace = (execution.trace or {}).get(def_row.code) if execution else None
    return _result_out(
        row,
        def_row,
        risk_engine.RiskEvaluation(
            definition_code=def_row.code,
            **{
                k: (trace or {}).get(k, [])
                for k in ("inputs", "matched", "suppressed", "hit_rule_codes")
            },
        ),
        _citations_of(db, row.id),
    )


# ---------------------------------------------------------------- 序列化


def _execution_brief(execution: RiskRuleExecution) -> RiskExecutionBrief:
    return RiskExecutionBrief(
        id=execution.id,
        rule_set_version=execution.rule_set_version,
        is_demo=execution.is_demo,
        calculated_by=execution.calculated_by,
        calculated_at=execution.calculated_at,
    )


def _citations_of(db: Session, risk_result_id: int) -> list[RiskCitation]:
    return list(
        db.scalars(
            select(RiskCitation)
            .where(RiskCitation.risk_result_id == risk_result_id)
            .order_by(RiskCitation.id)
        ).all()
    )


def _citations_by_result(
    db: Session, result_ids: list[int]
) -> dict[int, list[RiskCitation]]:
    if not result_ids:
        return {}
    rows = db.scalars(
        select(RiskCitation)
        .where(RiskCitation.risk_result_id.in_(result_ids))
        .order_by(RiskCitation.id)
    ).all()
    grouped: dict[int, list[RiskCitation]] = {}
    for cite in rows:
        grouped.setdefault(cite.risk_result_id, []).append(cite)
    return grouped


def _result_out(
    row: RiskResult,
    def_row: RiskDefinition,
    ev: risk_engine.RiskEvaluation,
    citations: list[RiskCitation],
) -> RiskResultOut:
    return RiskResultOut(
        definition_code=def_row.code,
        definition_name=def_row.name,
        system=def_row.system,
        system_name=risk_system_display_name(def_row.system),
        status=row.status,
        level=row.level,
        reject_reason=row.reject_reason,
        explanation=row.explanation,
        hit_rule_codes=row.hit_rule_codes,
        source=row.source,
        inputs=ev.inputs,
        matched=ev.matched,
        suppressed=ev.suppressed,
        citations=[
            RiskCitationOut.model_validate(c, from_attributes=True)
            for c in citations
        ],
        doctor_final_status=row.doctor_final_status,
        doctor_final_level=row.doctor_final_level,
        doctor_final_reason=row.doctor_final_reason,
        doctor_final_by=row.doctor_final_by,
        doctor_final_at=row.doctor_final_at,
        is_demo=row.is_demo,
    )
