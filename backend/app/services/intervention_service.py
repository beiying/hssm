"""Intervention 计算服务（G8）：门禁（State 与 Risk 均已算）→
结构化结论组装 → 纯函数引擎 → 确定性理由/空态文案 → 留痕与结果落库。

干预结论仅由规则引擎产生（LLM 不参与任何干预结论）；文案为确定性模板
组装，零 LLM、零外部网络调用；医生复核与算法结果分存、互不覆盖。
复查建议随每次计算整体重建（周期数字为演示示意）。
商品/服务映射恒空表空态（D08 未交付，不改变医学优先级）。
D07 未交付：条目与规则全部 is_demo，任何输出均为演示驱动数据。
"""
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.analysis_case import AnalysisCase
from app.models.intervention_definition import InterventionDefinition
from app.models.intervention_result import SOURCE_AI, InterventionResult
from app.models.intervention_rule import InterventionRule
from app.models.intervention_rule_execution import InterventionRuleExecution
from app.models.product_service import ProductService
from app.models.review_recommendation import ReviewRecommendation
from app.models.risk_definition import RiskDefinition
from app.models.risk_result import RiskResult
from app.models.risk_rule_execution import RiskRuleExecution
from app.models.state_rule_execution import StateRuleExecution
from app.models.system_state_result import SystemStateResult
from app.models.user import User
from app.rules import intervention_engine
from app.rules import intervention_templates
from app.rules.fixtures import intervention_rules as review_fixtures
from app.rules.intervention_engine import (
    CATEGORIES,
    ReviewRule,
    RiskConclusion,
    StateConclusion,
)
from app.schemas.intervention import (
    PRODUCT_MAPPING_NOTE,
    CaseInterventionsOut,
    DoctorReviewIn,
    InterventionCalculateOut,
    InterventionCategoryOut,
    InterventionExecutionBrief,
    InterventionItemOut,
    ReviewRecommendationOut,
    category_display_name,
)

DEF_STATUS_ACTIVE = "active"
RULE_STATUS_ACTIVE = "active"


# ---------------------------------------------------------------- 输入组装


def _load_definitions(db: Session) -> list[InterventionDefinition]:
    return list(
        db.scalars(
            select(InterventionDefinition)
            .where(InterventionDefinition.status == DEF_STATUS_ACTIVE)
            .order_by(InterventionDefinition.id)
        ).all()
    )


def _load_rules(
    db: Session,
) -> list[tuple[InterventionRule, InterventionDefinition]]:
    return list(
        db.execute(
            select(InterventionRule, InterventionDefinition)
            .join(
                InterventionDefinition,
                InterventionRule.definition_id == InterventionDefinition.id,
            )
            .where(
                InterventionRule.status == RULE_STATUS_ACTIVE,
                InterventionDefinition.status == DEF_STATUS_ACTIVE,
            )
            .order_by(InterventionRule.id)
        ).all()
    )


def _to_engine_inputs(
    def_rows: list[InterventionDefinition],
    rule_rows: list[tuple[InterventionRule, InterventionDefinition]],
) -> tuple[
    list[intervention_engine.InterventionDefinition],
    list[intervention_engine.InterventionRule],
]:
    """DB 行 → 引擎纯输入（规则内容与执行引擎分离，沿 G4/G7 模式）。"""
    definitions = [
        intervention_engine.InterventionDefinition(
            code=d.code, category=d.category, name=d.name,
            description=d.description, version=d.version,
        )
        for d in def_rows
    ]
    rules = []
    for r, d in rule_rows:
        rules.append(
            intervention_engine.InterventionRule(
                code=r.code,
                definition_code=d.code,
                name=r.name,
                condition=r.condition or {},
                contraindication=r.contraindication,
                priority_label=r.priority_label,
                require_review=r.require_review,
                conflicts=r.conflicts,
                version=r.version,
            )
        )
    return definitions, rules


def _load_review_rules() -> list[ReviewRule]:
    """复查演示规则：D07 未交付前由代码夹具驱动（转正时随规则库入库）。"""
    return [
        ReviewRule(
            code=e["code"], name=e["name"],
            priority_label=e["priority_label"],
            period_demo=e["period_demo"], condition=e["condition"],
            related_ref=e["related_ref"], version=e["version"],
        )
        for e in review_fixtures.REVIEW_ENTRIES
    ]


def _load_conclusions(
    db: Session, case_id: int
) -> tuple[list[StateConclusion], list[RiskConclusion], dict[str, Any]]:
    """从 G4/G7 结果表读取结构化结论（Decision Engine 的 State + Risk 输入）。"""
    state_rows = db.scalars(
        select(SystemStateResult).where(SystemStateResult.case_id == case_id)
    ).all()
    risk_rows = db.execute(
        select(RiskResult, RiskDefinition)
        .join(RiskDefinition, RiskResult.definition_id == RiskDefinition.id)
        .where(RiskResult.case_id == case_id)
    ).all()
    states = [
        StateConclusion(system=row.system, state=row.algorithm_state)
        for row in state_rows
    ]
    risks = [
        RiskConclusion(code=def_row.code, status=row.status, level=row.level)
        for row, def_row in risk_rows
    ]
    snapshot = {
        "state": {row.system: row.algorithm_state for row in state_rows},
        "risk": {
            def_row.code: {"status": row.status, "level": row.level}
            for row, def_row in risk_rows
        },
    }
    return states, risks, snapshot


def _serialize_evaluation(
    ev: intervention_engine.CategoryEvaluation,
) -> dict[str, Any]:
    return {
        "status": ev.status,
        "empty_reason": ev.empty_reason,
        "items": ev.items,
        "filtered": ev.filtered,
        "conflict_suppressed": ev.conflict_suppressed,
        "hit_rule_codes": ev.hit_rule_codes,
    }


# ---------------------------------------------------------------- 核心流程


def _gate_state_and_risk(db: Session, case_id: int) -> None:
    """门禁：State 与 Risk 均须已算（对齐侧栏流程 状态→风险→干预）。"""
    state_execution = db.scalar(
        select(StateRuleExecution)
        .where(StateRuleExecution.case_id == case_id)
        .order_by(StateRuleExecution.id.desc())
        .limit(1)
    )
    if state_execution is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "conflict",
                "message": "该AI分析尚无状态计算结果：请先在「系统总览」执行状态计算，"
                "再计算干预建议",
            },
        )
    risk_execution = db.scalar(
        select(RiskRuleExecution)
        .where(RiskRuleExecution.case_id == case_id)
        .order_by(RiskRuleExecution.id.desc())
        .limit(1)
    )
    if risk_execution is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "conflict",
                "message": "该AI分析尚无疾病风险计算结果：请先在「疾病风险」执行风险"
                "计算，再计算干预建议",
            },
        )


def _items_with_reason(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """条目快照 + 确定性理由文案（纯 dict，可直接落 JSON 列；零 LLM）。"""
    return [
        {**item, "reason": intervention_templates.render_item_reason(item)}
        for item in items
    ]


def _items_out(items: list[dict[str, Any]]) -> list[InterventionItemOut]:
    return [InterventionItemOut(**item) for item in items]


def _calculate_or_raise(
    db: Session, user: User, case: AnalysisCase
) -> InterventionCalculateOut:
    """执行一次干预计算：门禁→引擎→模板文案→新 execution 全留痕，
    结果刷新 algorithm 侧、医生侧保留；复查建议按本次执行整体重建。"""
    _gate_state_and_risk(db, case.id)

    states, risks, conclusion_snapshot = _load_conclusions(db, case.id)
    def_rows = _load_definitions(db)
    rule_rows = _load_rules(db)
    definitions, rules = _to_engine_inputs(def_rows, rule_rows)
    evaluation = intervention_engine.evaluate_interventions(
        states, risks, definitions, rules
    )
    reviews = intervention_engine.evaluate_review_recommendations(
        states, risks, _load_review_rules()
    )

    is_demo = all(d.is_demo for d in def_rows) and all(
        r.is_demo for r, _ in rule_rows
    )
    versions = sorted(
        {d.version for d in def_rows} | {r.version for r, _ in rule_rows}
    )
    execution = InterventionRuleExecution(
        case_id=case.id,
        rule_set_version=",".join(versions) if versions else "none",
        input_snapshot={
            "state": conclusion_snapshot["state"],
            "risk": conclusion_snapshot["risk"],
            "review_rule_version": review_fixtures.RULE_SET_VERSION,
        },
        trace={
            category: _serialize_evaluation(ev)
            for category, ev in evaluation.items()
        },
        result_summary=intervention_engine.summarize(
            evaluation, review_count=len(reviews)
        ),
        is_demo=is_demo,
        calculated_by=user.id,
        calculated_at=datetime.now(UTC),
    )
    db.add(execution)
    db.flush()  # 取 execution.id 供结果行与复查行回指

    existing = {
        row.category: row
        for row in db.scalars(
            select(InterventionResult).where(InterventionResult.case_id == case.id)
        ).all()
    }
    for category in CATEGORIES:
        ev = evaluation[category]
        row = existing.get(category)
        if row is None:
            row = InterventionResult(case_id=case.id, category=category, items=[])
            db.add(row)
        # 仅刷新算法侧；doctor_final_* 分存不覆盖
        row.status = ev.status
        row.empty_reason = ev.empty_reason
        row.items = _items_with_reason(ev.items)
        row.execution_id = execution.id
        row.is_demo = is_demo

    # 复查建议：按本次执行整体重建（历史留 execution 留痕可查）
    db.execute(
        delete(ReviewRecommendation).where(
            ReviewRecommendation.case_id == case.id
        )
    )
    for review in reviews:
        db.add(
            ReviewRecommendation(
                case_id=case.id,
                code=review["code"],
                name=review["name"],
                priority_label=review["priority_label"],
                period_demo=review["period_demo"],
                related_ref=review["related_ref"],
                rule_version=review["rule_version"],
                execution_id=execution.id,
                is_demo=is_demo,
            )
        )

    db.commit()
    db.refresh(execution)

    return InterventionCalculateOut(
        execution=_execution_brief(execution),
        summary=execution.result_summary,
        categories=_category_outs(db, case.id, execution),
        review_recommendations=_review_outs(db, case.id),
        product_services_count=_product_services_count(db),
        product_mappings=[],
        product_mapping_note=PRODUCT_MAPPING_NOTE,
    )


def get_case_interventions(db: Session, case: AnalysisCase) -> CaseInterventionsOut:
    """恒定五类 + 逐类结果 + 复查建议 + 商品映射空态 + 最新 execution 追溯；
    未计算显式空态。calculated 判据（AI-triple-engine）：规则 execution 或
    AI 结果行任一存在。"""
    execution = db.scalar(
        select(InterventionRuleExecution)
        .where(InterventionRuleExecution.case_id == case.id)
        .order_by(InterventionRuleExecution.id.desc())
        .limit(1)
    )
    result_rows = db.scalars(
        select(InterventionResult).where(InterventionResult.case_id == case.id)
    ).all()
    ai_rows = [r for r in result_rows if r.source == SOURCE_AI]
    return CaseInterventionsOut(
        case_id=case.id,
        case_name=case.name,
        calculated=execution is not None or bool(ai_rows),
        is_demo=(
            ai_rows[0].is_demo
            if ai_rows
            else (execution.is_demo if execution is not None else True)
        ),
        latest_execution=_execution_brief(execution) if execution else None,
        categories=_category_outs(db, case.id, execution),
        review_recommendations=_review_outs(db, case.id),
        product_services_count=_product_services_count(db),
        product_mappings=[],
        product_mapping_note=PRODUCT_MAPPING_NOTE,
    )


def doctor_review_intervention(
    db: Session,
    user: User,
    case: AnalysisCase,
    category: str,
    payload: DoctorReviewIn,
) -> InterventionCategoryOut:
    """写入/更新医生复核结论：保留算法结果与既有追溯，仅落 doctor_final_*。"""
    if category not in CATEGORIES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={
                "code": "validation_error",
                "message": f"未知干预类别：{category}（恒定五类："
                f"{','.join(CATEGORIES)}）",
            },
        )
    row = db.scalar(
        select(InterventionResult).where(
            InterventionResult.case_id == case.id,
            InterventionResult.category == category,
        )
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "conflict",
                "message": "该AI分析尚未执行干预计算，请先计算后再填写医生复核结论",
            },
        )

    row.doctor_final_status = payload.status
    row.doctor_final_reason = payload.reason.strip()
    row.doctor_final_by = user.id
    row.doctor_final_at = datetime.now(UTC)
    db.commit()

    execution = db.scalar(
        select(InterventionRuleExecution)
        .where(InterventionRuleExecution.case_id == case.id)
        .order_by(InterventionRuleExecution.id.desc())
        .limit(1)
    )
    outs = _category_outs(db, case.id, execution)
    return next(c for c in outs if c.category == category)


# 为 API 层保留公开入口名（沿 risk_service 命名习惯）
calculate_case_interventions = _calculate_or_raise


# ---------------------------------------------------------------- 序列化


def _execution_brief(
    execution: InterventionRuleExecution | None,
) -> InterventionExecutionBrief:
    return InterventionExecutionBrief(
        id=execution.id,
        rule_set_version=execution.rule_set_version,
        is_demo=execution.is_demo,
        calculated_by=execution.calculated_by,
        calculated_at=execution.calculated_at,
    )


def _category_outs(
    db: Session,
    case_id: int,
    execution: InterventionRuleExecution | None,
) -> list[InterventionCategoryOut]:
    """恒定五类序列化；trace（禁忌过滤/冲突裁决）取最新 execution。"""
    results = {
        row.category: row
        for row in db.scalars(
            select(InterventionResult).where(InterventionResult.case_id == case_id)
        ).all()
    }
    trace = execution.trace if execution is not None else {}
    outs: list[InterventionCategoryOut] = []
    for category in CATEGORIES:
        row = results.get(category)
        ev_trace = trace.get(category, {})
        empty_reason = row.empty_reason if row is not None else None
        empty_reason_text = (
            intervention_templates.render_empty_reason(category, empty_reason)
            if empty_reason
            else None
        )
        outs.append(
            InterventionCategoryOut(
                category=category,
                category_name=category_display_name(category),
                status=row.status if row is not None else None,
                source=row.source if row is not None else None,
                empty_reason=empty_reason,
                empty_reason_text=empty_reason_text,
                items=_items_out(row.items) if row is not None else [],
                filtered=ev_trace.get("filtered", []),
                conflict_suppressed=ev_trace.get("conflict_suppressed", []),
                hit_rule_codes=ev_trace.get("hit_rule_codes", []),
                # 类别级引用快照（Knowledge-evidence-mode：AI 行的 intervention_results.citations）
                citations=(row.citations or []) if row is not None else [],
                doctor_final_status=row.doctor_final_status if row is not None else None,
                doctor_final_reason=row.doctor_final_reason if row is not None else None,
                doctor_final_by=row.doctor_final_by if row is not None else None,
                doctor_final_at=row.doctor_final_at if row is not None else None,
                is_demo=row.is_demo if row is not None else True,
            )
        )
    return outs


def _review_outs(db: Session, case_id: int) -> list[ReviewRecommendationOut]:
    rows = db.scalars(
        select(ReviewRecommendation)
        .where(ReviewRecommendation.case_id == case_id)
        .order_by(ReviewRecommendation.id)
    ).all()
    return [
        ReviewRecommendationOut(
            code=r.code,
            name=r.name,
            priority_label=r.priority_label,
            period_demo=r.period_demo,
            related_ref=r.related_ref,
            rule_version=r.rule_version,
            is_demo=r.is_demo,
        )
        for r in rows
    ]


def _product_services_count(db: Session) -> int:
    """商品/服务映射恒空表（D08 未交付）：计数恒 0，空态呈现。"""
    return len(db.scalars(select(ProductService.id)).all())
