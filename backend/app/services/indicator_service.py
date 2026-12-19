"""OCR 指标行：字典映射、标准化、单位换算、人工校验与门禁。

本层是数据层处理：不产生任何状态判断、风险等级、诊断或建议；
"abnormal" 仅表示数值超出报告原始参考范围的数据层比较结果。
标准化仅按字典规则执行，无法映射/换算/解析时保持为空，不得猜测。
"""
import re
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.indicator_dictionary import IndicatorDictionary
from app.models.ocr_indicator import (
    FLAG_ABNORMAL,
    FLAG_LOW_CONFIDENCE,
    FLAG_NORMAL,
    FLAG_UNRECOGNIZED,
    OcrIndicator,
)
from app.models.ocr_task import OcrTask, STATUS_CALCULABLE, STATUS_CONFIRMED, STATUS_WAITING_REVIEW
from app.models.user import User
from app.ocr.field_check import (
    canonical_unit,
    check_item_fields,
    find_duplicate_names,
    parse_reference,  # noqa: F401  （单一实现在 app/ocr/field_check，此处重导出）
    parse_value,
    split_reference_unit,
    value_outside_reference,
)

# 低置信阈值（D01 验收口径未交付前的工程默认值）
LOW_CONFIDENCE_THRESHOLD = 0.75


def _normalize_name(name: str) -> str:
    return re.sub(r"\s+", "", name).lower()


def match_dictionary(db: Session, raw_name: str) -> IndicatorDictionary | None:
    """按标准名或别名精确匹配（忽略空白与大小写）。"""
    target = _normalize_name(raw_name)
    if not target:
        return None
    for entry in db.scalars(select(IndicatorDictionary)).all():
        candidates = [entry.standard_name, *entry.aliases]
        if any(_normalize_name(c) == target for c in candidates):
            return entry
    return None


def _effective_unit_and_reference(
    raw_unit: str | None, raw_reference: str | None
) -> tuple[str | None, str | None]:
    """单位缺失或单位列里其实是参考范围时，从原文收回单位。不改 raw 留痕。"""
    unit = canonical_unit(raw_unit)
    reference = raw_reference
    if reference and not unit:
        reference, unit = split_reference_unit(reference)
    elif unit and not reference:
        body, recovered = split_reference_unit(raw_unit)
        if recovered and body and (
            body[:1] in "≤≥＜＞<>" or parse_reference(body) is not None
        ):
            reference, unit = body, recovered
    return unit, reference


def _apply_conversion(
    entry: IndicatorDictionary, raw_unit: str | None, value: float
) -> float | None:
    unit = canonical_unit(raw_unit)
    standard = canonical_unit(entry.standard_unit)
    if unit == standard:
        return value
    for rule in entry.unit_conversion or []:
        if canonical_unit(rule.get("from_unit")) == unit:
            return round(value * float(rule["factor"]), 4)
    return None  # 无换算规则：不换算、不猜测


def refresh_row_state(row: OcrIndicator, entry: IndicatorDictionary | None) -> None:
    """按现行 raw 字段与映射重算 flag / normalized_*。"""
    value = parse_value(row.raw_value)
    unit, reference = _effective_unit_and_reference(row.raw_unit, row.raw_reference_range)
    row.normalized_indicator_id = entry.id if entry is not None else None
    if entry is None:
        row.normalized_value = None
        row.normalized_unit = None
        row.flag = FLAG_UNRECOGNIZED
    else:
        row.normalized_unit = entry.standard_unit
        if value is None:
            row.normalized_value = None
        else:
            row.normalized_value = _apply_conversion(entry, unit, value)
        confidence = row.confidence if row.confidence is not None else 1.0
        if confidence < LOW_CONFIDENCE_THRESHOLD:
            row.flag = FLAG_LOW_CONFIDENCE
        else:
            bounds = parse_reference(reference)
            if bounds is not None and value is not None and value_outside_reference(value, bounds):
                row.flag = FLAG_ABNORMAL
            else:
                row.flag = FLAG_NORMAL


def _needs_review(row: OcrIndicator) -> bool:
    if row.flag != FLAG_NORMAL:
        return True
    # 有值但无法解析为数值：无法标准化，必须人工处置
    return row.raw_value is not None and parse_value(row.raw_value) is None


def create_rows_from_result(db: Session, task: OcrTask, result: dict[str, Any]) -> None:
    """解析成功后按引擎输出创建指标行（raw 与引擎快照 ocr_original 并存）。

    公共层 needs_review（与引擎无关，Mock 同样适用）：
    - 既有 flag 规则（低置信/异常/未映射/数值不可解析）；
    - 字段校验任一不过（数值/单位/参考范围/指标名，见 app/ocr/field_check）；
    - 行置信度低于 OCR_REVIEW_CONF_THRESHOLD（默认 0.85）；
    - 同名指标重复（如跨页）：保留全部行交人工裁决，不自动取舍。
    """
    items = list(result.get("items", []))
    duplicates = find_duplicate_names(items)
    threshold = get_settings().ocr_review_conf_threshold
    for item in items:
        raw_name = str(item.get("raw_name", "")).strip()
        entry = match_dictionary(db, raw_name)
        row = OcrIndicator(
            ocr_task_id=task.id,
            raw_name=raw_name,
            raw_value=item.get("value"),
            raw_unit=item.get("unit"),
            raw_reference_range=item.get("reference_raw"),
            confidence=float(item["confidence"]) if item.get("confidence") is not None else None,
            ocr_original={
                "name": raw_name,
                "value": item.get("value"),
                "unit": item.get("unit"),
                "reference_raw": item.get("reference_raw"),
                "confidence": item.get("confidence"),
            },
        )
        refresh_row_state(row, entry)
        needs = _needs_review(row) or bool(check_item_fields(item, entry))
        if row.confidence is not None and row.confidence < threshold:
            needs = True
        if re.sub(r"\s+", "", raw_name).lower() in duplicates:
            needs = True  # 同名重复：保留行，人工裁决
        row.needs_review = needs
        db.add(row)
    db.commit()


def get_row(db: Session, row_id: int) -> OcrIndicator | None:
    return db.get(OcrIndicator, row_id)


def update_row(
    db: Session,
    user: User,
    row: OcrIndicator,
    fields: set[str],
    payload: Any,
) -> OcrIndicator:
    """人工修正/换映射/逐条确认。raw_* 为现行值，引擎原始输出留在 ocr_original。"""
    raw_fields = ("raw_name", "raw_value", "raw_unit", "raw_reference_range")
    changed: list[str] = []
    for name in raw_fields:
        if name in fields and getattr(payload, name) != getattr(row, name):
            setattr(row, name, getattr(payload, name))
            changed.append(name)

    # 映射来源：显式指定 > 名称变更后自动重匹配 > 维持现状
    entry: IndicatorDictionary | None = None
    if "normalized_indicator_id" in fields:
        requested = getattr(payload, "normalized_indicator_id")
        if requested is not None:
            entry = db.get(IndicatorDictionary, requested)
            if entry is None:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail={
                        "code": "validation_error",
                        "message": "指定的标准指标不存在（字典中无此条目）",
                    },
                )
        # requested 为 None：显式解除映射
    elif "raw_name" in changed:
        entry = match_dictionary(db, row.raw_name)
    else:
        if row.normalized_indicator_id is not None:
            entry = db.get(IndicatorDictionary, row.normalized_indicator_id)

    refresh_row_state(row, entry)

    if changed:
        row.edited_by = user.id
        row.edited_at = datetime.now(UTC)
    if getattr(payload, "reviewed", False):
        row.reviewed_by = user.id
        row.reviewed_at = datetime.now(UTC)
        row.needs_review = False
    else:
        row.needs_review = _needs_review(row)

    db.commit()
    db.refresh(row)
    return row


def delete_rows(db: Session, user: User, task: OcrTask, row_ids: list[int]) -> list[OcrIndicator]:
    """删除指标行（人工裁决：误识别/无关行不进校验与计算）。

    - 仅待校验状态可删（已确认/可计算任务锁定，变更走重新解析）；
    - 删除即合法处置：待校验行删后不再拦确认门禁；
    - 留痕：行内容摘要进审计日志（ocr_indicator_deleted）；
      引擎原始输出全量保留在 task.result，删行不破坏引擎层留痕；
    - 全量校验属主后原子删除：任一 id 不属本任务 → 404 整体不动。
    """
    if task.status != STATUS_WAITING_REVIEW:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "conflict",
                "message": "仅待校验状态的任务可删除指标行（已确认后的增删请重新解析）",
            },
        )
    rows = db.scalars(
        select(OcrIndicator).where(
            OcrIndicator.ocr_task_id == task.id, OcrIndicator.id.in_(row_ids)
        )
    ).all()
    by_id = {r.id: r for r in rows}
    missing = [rid for rid in row_ids if rid not in by_id]
    if missing:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)
    for row in rows:
        db.delete(row)
    db.commit()
    return list(rows)


def review_rows(db: Session, user: User, task: OcrTask, row_ids: list[int]) -> list[OcrIndicator]:
    """批量确认指标行（逐条「确认」的批量形态）：标记已对照原件、处置完成。

    - 仅待校验状态（与单条确认/删除同门禁）；
    - 全量校验属主后原子执行：任一 id 不属本任务 → 404 整体不动；
    - 与 update_row(reviewed=True) 同语义：盖 reviewed_by/at、needs_review=False，
      不改动 raw 字段与标准化结果。
    """
    if task.status != STATUS_WAITING_REVIEW:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "conflict",
                "message": "仅待校验状态的任务可批量确认指标行（已确认后的变更请重新解析）",
            },
        )
    rows = db.scalars(
        select(OcrIndicator).where(
            OcrIndicator.ocr_task_id == task.id, OcrIndicator.id.in_(row_ids)
        )
    ).all()
    by_id = {r.id: r for r in rows}
    if any(rid not in by_id for rid in row_ids):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)
    now = datetime.now(UTC)
    for row in rows:
        row.reviewed_by = user.id
        row.reviewed_at = now
        row.needs_review = False
    db.commit()
    return list(rows)


def confirm_task(db: Session, user: User, task: OcrTask) -> tuple[OcrTask, str | None]:
    """校验门禁：全部 needs_review 行处置后方可确认。

    confirmed = 医生已完成校验；calculable = 存在 ≥1 行有效映射（D03 数据
    充分度规则未交付前的夹具级判定），否则停留 confirmed 并说明原因。
    """
    if task.status != STATUS_WAITING_REVIEW:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"code": "conflict", "message": "仅待校验状态的任务可以确认"},
        )
    if not task.indicators:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "conflict",
                "message": "任务无可校验指标行（历史数据或已全部删除），请先重新解析",
            },
        )
    pending = [r for r in task.indicators if r.needs_review]
    if pending:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "conflict",
                "message": f"存在 {len(pending)} 条未处置的待校验指标（低置信/异常/未映射），请先逐条确认、修正或删除",
            },
        )

    task.status = STATUS_CONFIRMED
    task.confirmed_by = user.id
    task.confirmed_at = datetime.now(UTC)

    mapped = [r for r in task.indicators if r.normalized_indicator_id is not None]
    note: str | None = None
    if mapped:
        task.status = STATUS_CALCULABLE
        task.calculated_at = datetime.now(UTC)
    else:
        note = "无有效指标映射，暂不可计算（数据不足，不产生结论）"

    db.commit()
    db.refresh(task)
    return task, note
