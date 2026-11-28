"""Admin-console 规则管理服务（②）：三类规则参数化 CRUD + 版本流转 + 纯函数试算。

版本流转：新建=draft → 激活=同 code 旧 active 转 retired（引擎恒单 active）→
回滚=激活旧版本行；整 code 下线=retire。引擎/检索读表逻辑零改动。
校验双层：Pydantic 结构 + 引擎 dataclass 语义（operator/system/action 枚举、
干预条件结构）；指标必须在标准字典内。所有变更写审计。
试算为纯函数：对指定案例的当前输入/结论跑引擎，零 LLM 零落库零副作用。
"""
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit import logger as audit
from app.models.analysis_case import AnalysisCase
from app.models.indicator_dictionary import IndicatorDictionary
from app.models.intervention_definition import InterventionDefinition
from app.models.intervention_rule import InterventionRule
from app.models.risk_definition import RiskDefinition
from app.models.risk_rule import RiskRule
from app.models.state_rule import StateRule
from app.models.user import User
from app.rules import engine, intervention_engine, risk_engine
from app.schemas.admin import InterventionRuleIn, RiskRuleIn, StateRuleIn
from app.services import intervention_service, state_service

FAMILIES = ("state", "risk", "intervention")
ADMIN_SOURCE = "admin-ui"


def _family_model(family: str):
    if family == "state":
        return StateRule
    if family == "risk":
        return RiskRule
    if family == "intervention":
        return InterventionRule
    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail={"code": "not_found", "message": f"未知规则类型：{family}"},
    )


def _validation_error(message: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        detail={"code": "validation_error", "message": message},
    )


# ---------------------------------------------------------------- 序列化


def _row_out(row: Any) -> dict:
    data = {
        "id": row.id,
        "code": row.code,
        "name": row.name,
        "version": row.version,
        "status": row.status,
        "is_demo": row.is_demo,
        "source": row.source,
        "created_by": row.created_by,
        "created_at": row.created_at,
    }
    if isinstance(row, StateRule):
        data.update(
            system=row.system,
            condition=row.condition,
            action=row.action,
            priority=row.priority,
            exclusive_group=row.exclusive_group,
        )
    elif isinstance(row, RiskRule):
        data.update(
            definition_id=row.definition_id,
            condition=row.condition,
            action=row.action,
            priority=row.priority,
            exclusive_group=row.exclusive_group,
        )
    else:
        data.update(
            definition_id=row.definition_id,
            condition=row.condition,
            contraindication=row.contraindication,
            priority_label=row.priority_label,
            require_review=row.require_review,
            conflicts=row.conflicts,
        )
    return data


# ---------------------------------------------------------------- 查询


def list_rules(
    db: Session,
    family: str,
    q: str | None = None,
    is_demo: bool | None = None,
    rule_status: str | None = None,
) -> list[dict]:
    """按 code 分组：取 active 行（无 active 取最新行）作为该 code 的代表。"""
    model = _family_model(family)
    rows = db.scalars(select(model).order_by(model.code, model.id)).all()
    grouped: dict[str, Any] = {}
    for row in rows:
        current = grouped.get(row.code)
        if current is None:
            grouped[row.code] = row
        elif row.status == "active":
            grouped[row.code] = row  # active 行优先（后写覆盖非 active 代表）
        elif current.status != "active" and row.id > current.id:
            grouped[row.code] = row
    items = [_row_out(r) for r in grouped.values()]
    if q:
        items = [i for i in items if q.lower() in i["code"].lower() or q in i["name"]]
    if is_demo is not None:
        items = [i for i in items if i["is_demo"] is is_demo]
    if rule_status:
        items = [i for i in items if i["status"] == rule_status]
    return items


def list_versions(db: Session, family: str, code: str) -> list[dict]:
    model = _family_model(family)
    rows = db.scalars(
        select(model).where(model.code == code).order_by(model.id.desc())
    ).all()
    return [_row_out(r) for r in rows]


# ---------------------------------------------------------------- 新建版本


def _require_indicator(db: Session, code: str) -> None:
    found = db.scalar(
        select(IndicatorDictionary).where(IndicatorDictionary.code == code)
    )
    if found is None:
        raise _validation_error(f"指标 {code} 不在标准字典（indicator_dictionary）内")


def _engine_validated(payload: dict, family: str) -> dict:
    """Pydantic 结构 + 引擎 dataclass 语义双重校验；返回可落库字段。"""
    try:
        if family == "state":
            parsed = StateRuleIn.model_validate(payload)
            engine.RuleInput(
                code=parsed.code,
                system=parsed.system,
                name=parsed.name,
                indicator=parsed.condition.indicator,
                operator=parsed.condition.operator,
                threshold=parsed.condition.threshold,
                action=parsed.action,
                priority=parsed.priority,
                exclusive_group=parsed.exclusive_group,
                version="validate",
            )
            return parsed.model_dump()
        if family == "risk":
            parsed = RiskRuleIn.model_validate(payload)
            risk_engine.RiskRule(
                code=parsed.code,
                definition_code=parsed.definition,
                name=parsed.name,
                indicator=parsed.condition.indicator,
                operator=parsed.condition.operator,
                threshold=parsed.condition.threshold,
                action=parsed.action,
                priority=parsed.priority,
                exclusive_group=parsed.exclusive_group,
                version="validate",
            )
            return parsed.model_dump()
        parsed = InterventionRuleIn.model_validate(payload)
        intervention_engine.InterventionRule(
            code=parsed.code,
            definition_code=parsed.definition,
            name=parsed.name,
            condition=parsed.condition,
            contraindication=parsed.contraindication,
            priority_label=parsed.priority_label,
            require_review=parsed.require_review,
            conflicts=parsed.conflicts,
            version="validate",
        )
        return parsed.model_dump()
    except ValueError as exc:  # 引擎 dataclass 语义校验（枚举/条件结构）
        raise _validation_error(str(exc)) from exc


def create_rule(db: Session, user: User, family: str, payload: dict) -> dict:
    model = _family_model(family)
    fields = _engine_validated(payload, family)
    condition = fields.get("condition") or {}
    if family in ("state", "risk"):
        _require_indicator(db, condition.get("indicator", ""))

    definition_id: int | None = None
    if family in ("risk", "intervention"):
        def_model = RiskDefinition if family == "risk" else InterventionDefinition
        def_row = db.scalar(
            select(def_model).where(def_model.code == fields["definition"])
        )
        if def_row is None:
            raise _validation_error(f"未知的 {family} 定义：{fields['definition']}")
        definition_id = def_row.id

    existing = db.scalars(select(model).where(model.code == fields["code"])).all()
    current_active = next((r for r in existing if r.status == "active"), None)
    # 版本号只计 admin 前缀行（夹具版本 demo-* 不计入）：首个管理台版本=admin-1
    admin_count = len([r for r in existing if r.version.startswith("admin-")])
    row_kwargs: dict[str, Any] = {
        "code": fields["code"],
        "name": fields["name"],
        "version": f"admin-{admin_count + 1}",
        "status": "draft",
        "is_demo": current_active.is_demo if current_active else True,
        "source": ADMIN_SOURCE,
        "created_by": user.id,
    }
    if family == "state":
        row_kwargs.update(
            system=fields["system"],
            condition=condition,
            action=fields["action"],
            priority=fields["priority"],
            exclusive_group=fields["exclusive_group"],
        )
    elif family == "risk":
        row_kwargs.update(
            definition_id=definition_id,
            condition=condition,
            action=fields["action"],
            priority=fields["priority"],
            exclusive_group=fields["exclusive_group"],
        )
    else:
        row_kwargs.update(
            definition_id=definition_id,
            condition=fields["condition"],
            contraindication=fields["contraindication"],
            priority_label=fields["priority_label"],
            require_review=fields["require_review"],
            conflicts=fields["conflicts"],
        )
    row = model(**row_kwargs)
    db.add(row)
    db.commit()
    db.refresh(row)
    audit.record(
        db,
        event_type=audit.EVENT_RULE_CREATED,
        user_id=user.id,
        entity_type=f"{family}_rule",
        entity_id=row.id,
        meta={"family": family, "code": row.code, "version": row.version},
    )
    return _row_out(row)


# ---------------------------------------------------------------- 激活/下线


def _get_row(db: Session, family: str, row_id: int) -> Any:
    model = _family_model(family)
    row = db.get(model, row_id)
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "not_found", "message": f"规则行 {row_id} 不存在"},
        )
    return row


def activate(db: Session, user: User, family: str, row_id: int) -> dict:
    row = _get_row(db, family, row_id)
    model = _family_model(family)
    previous = [
        r.id
        for r in db.scalars(
            select(model).where(
                model.code == row.code, model.status == "active", model.id != row.id
            )
        ).all()
    ]
    for old in db.scalars(
        select(model).where(
            model.code == row.code, model.status == "active", model.id != row.id
        )
    ).all():
        old.status = "retired"
    row.status = "active"
    db.commit()
    db.refresh(row)
    audit.record(
        db,
        event_type=audit.EVENT_RULE_ACTIVATED,
        user_id=user.id,
        entity_type=f"{family}_rule",
        entity_id=row.id,
        meta={"family": family, "code": row.code, "version": row.version,
              "retired_row_ids": previous},
    )
    return _row_out(row)


def retire(db: Session, user: User, family: str, row_id: int) -> dict:
    row = _get_row(db, family, row_id)
    row.status = "retired"
    db.commit()
    db.refresh(row)
    audit.record(
        db,
        event_type=audit.EVENT_RULE_RETIRED,
        user_id=user.id,
        entity_type=f"{family}_rule",
        entity_id=row.id,
        meta={"family": family, "code": row.code, "version": row.version},
    )
    return _row_out(row)


# ---------------------------------------------------------------- 试算（纯函数）


def dry_run(
    db: Session, user: User, family: str, row_id: int, case_id: int
) -> dict:
    row = _get_row(db, family, row_id)
    if db.get(AnalysisCase, case_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "not_found", "message": f"AI分析 {case_id} 不存在"},
        )
    condition = row.condition or {}
    detail: dict[str, Any]
    if family == "state":
        observations = state_service._build_observations(db, case_id)
        rule_input = engine.RuleInput(
            code=row.code, system=row.system, name=row.name,
            indicator=condition["indicator"], operator=condition["operator"],
            threshold=condition["threshold"], action=row.action,
            priority=row.priority, exclusive_group=row.exclusive_group,
            version=row.version,
        )
        ev = engine.evaluate(observations, [rule_input])[row.system]
        matched = row.code in ev.hit_rule_codes
        detail = {
            "system": ev.system, "state": ev.state,
            "hit_rule_codes": ev.hit_rule_codes,
            "matched_rules": ev.matched, "inputs": ev.inputs,
        }
    elif family == "risk":
        observations = state_service._build_observations(db, case_id)
        def_row = db.get(RiskDefinition, row.definition_id)
        eng_def = risk_engine.RiskDefinition(
            code=def_row.code, name=def_row.name, system=def_row.system,
            description=def_row.description, version=def_row.version,
        )
        eng_rule = risk_engine.RiskRule(
            code=row.code, definition_code=def_row.code, name=row.name,
            indicator=condition["indicator"], operator=condition["operator"],
            threshold=condition["threshold"], action=row.action,
            priority=row.priority, exclusive_group=row.exclusive_group,
            version=row.version,
        )
        ev = risk_engine.evaluate_risk(observations, [eng_def], [eng_rule])[def_row.code]
        matched = row.code in ev.hit_rule_codes
        detail = {
            "definition_code": ev.definition_code, "status": ev.status,
            "level": ev.level, "hit_rule_codes": ev.hit_rule_codes,
            "matched_rules": ev.matched, "inputs": ev.inputs,
        }
    else:
        states, risks, snapshot = intervention_service._load_conclusions(db, case_id)
        matched = intervention_engine._condition_matches(
            row.condition,
            {c.system: c for c in states},
            {c.code: c for c in risks},
        )
        detail = {"condition": row.condition, "conclusions_snapshot": snapshot}
    audit.record(
        db,
        event_type=audit.EVENT_RULE_DRY_RUN,
        user_id=user.id,
        entity_type=f"{family}_rule",
        entity_id=row.id,
        meta={"case_id": case_id, "matched": matched},
    )
    return {
        "family": family,
        "rule_code": row.code,
        "rule_version": row.version,
        "rule_status": row.status,
        "case_id": case_id,
        "matched": matched,
        "detail": detail,
    }
