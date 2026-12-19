"""G9：异常指标三态标记（数据层派生 + 医生覆盖标注）。

派生为纯几何比较：值位于报告参考区间内且距上下限 ≤ 比例×区间宽度 → 临界。
非医学结论；BORDERLINE_RATIO_DEMO 为 is_demo 演示参数，D02（参考范围策略）
交付后按正式口径替换，结构不动。医生标注与算法派生分存留痕，
不改变 G3 flag 现有语义、needs_review 门禁与 G4~G8 引擎输入。
"""
from datetime import UTC, datetime

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.analysis_case import AnalysisCase
from app.models.ocr_indicator import (
    FLAG_LOW_CONFIDENCE,
    FLAG_UNRECOGNIZED,
    MARK_ABNORMAL,
    MARK_BORDERLINE,
    MARK_NORMAL,
    OcrIndicator,
)
from app.models.ocr_task import (
    STATUS_CALCULABLE,
    STATUS_PARSING,
    STATUS_PENDING,
    STATUS_WAITING_REVIEW,
    OcrTask,
)
from app.models.report_file import ReportFile
from app.models.state_rule_execution import StateRuleExecution
from app.models.user import User
from app.schemas.indicator import (
    BorderlineRuleOut,
    CaseIndicatorsOut,
    IndicatorMarkRowOut,
    StateUsageOut,
)
from app.services.indicator_service import parse_reference, parse_value

# 演示参数（is_demo）：临界=距报告参考边界 ≤10% 区间宽度；D02 转正时替换
BORDERLINE_RATIO_DEMO = 0.1
MARK_NOT_COMPARABLE = "not_comparable"
BORDERLINE_RULE_NOTE = (
    "临界＝数值位于报告参考区间内且距上下限 ≤10% 区间宽度：数据层几何比较"
    "（演示参数，非医学结论），D02 参考范围策略交付后按正式口径替换"
)


def derive_mark(
    flag: str,
    raw_value: str | None,
    raw_reference_range: str | None,
    ratio: float = BORDERLINE_RATIO_DEMO,
) -> str:
    """三态派生（纯函数）：unrecognized/low_confidence 透传 > 异常 > 临界 > 正常；
    无参考范围或无值 → not_comparable（不猜测）。值与范围均取报告原始层。"""
    if flag == FLAG_UNRECOGNIZED:
        return FLAG_UNRECOGNIZED
    if flag == FLAG_LOW_CONFIDENCE:
        return FLAG_LOW_CONFIDENCE
    value = parse_value(raw_value)
    bounds = parse_reference(raw_reference_range)
    if value is None or bounds is None:
        return MARK_NOT_COMPARABLE
    lo, hi = bounds
    from app.ocr.field_check import value_outside_reference

    if value_outside_reference(value, bounds):
        return MARK_ABNORMAL
    if lo is None or hi is None:
        return MARK_NORMAL  # 单侧范围没有区间宽度，不派生临界
    if min(value - lo, hi - value) <= ratio * (hi - lo):
        return MARK_BORDERLINE
    return MARK_NORMAL


def _state_usage_by_row(db: Session, case_id: int) -> dict[int, list[StateUsageOut]]:
    """从最新 State execution 留痕反查「行 → 参与系统 + 命中规则码」。

    只读引用已留痕数据（不重算、不改引擎）：inputs.source.row_id 定位参与行，
    matched 快照的 condition_text 首段即指标 code（快照自包含，规则表后续
    改动不影响历史追溯）。命中被互斥组抑制的规则不在此列（详见 P07 追溯）。
    """
    execution = db.scalar(
        select(StateRuleExecution)
        .where(StateRuleExecution.case_id == case_id)
        .order_by(StateRuleExecution.id.desc())
        .limit(1)
    )
    if execution is None:
        return {}
    usage: dict[int, list[StateUsageOut]] = {}
    for system, entry in (execution.trace or {}).items():
        matched_by_indicator: dict[str, list[str]] = {}
        for snap in entry.get("matched", []):
            indicator = str(snap.get("condition_text", "")).split(" ", 1)[0]
            if indicator:
                matched_by_indicator.setdefault(indicator, []).append(snap["code"])
        for inp in entry.get("inputs", []):
            row_id = (inp.get("source") or {}).get("row_id")
            if row_id is None:
                continue
            usage.setdefault(int(row_id), []).append(
                StateUsageOut(
                    system=system,
                    rule_codes=matched_by_indicator.get(inp.get("code"), []),
                )
            )
    return usage


def _fetch_rows(
    db: Session,
    case_id: int,
    row_id: int | None = None,
    calculable_only: bool = True,
):
    """案例下任务的指标行（join 任务与文件供来源追溯）。"""
    stmt = (
        select(OcrIndicator, OcrTask, ReportFile)
        .join(OcrTask, OcrIndicator.ocr_task_id == OcrTask.id)
        .join(ReportFile, OcrTask.file_id == ReportFile.id)
        .where(ReportFile.analysis_case_id == case_id)
        .order_by(OcrTask.id, OcrIndicator.id)
    )
    if calculable_only:
        # 勾选参与 AI 分析（用户 2026-12-04）：取消勾选的报告不进指标 Tab / 报告
        stmt = stmt.where(
            OcrTask.status == STATUS_CALCULABLE, OcrTask.selected_for_analysis.is_(True)
        )
    if row_id is not None:
        stmt = stmt.where(OcrIndicator.id == row_id)
    return db.execute(stmt).all()


def _row_out(
    row: OcrIndicator,
    task: OcrTask,
    file: ReportFile,
    usage: list[StateUsageOut],
    user_names: dict[int, str],
) -> IndicatorMarkRowOut:
    entry = row.dictionary
    return IndicatorMarkRowOut(
        id=row.id,
        raw_name=row.raw_name,
        code=entry.code if entry is not None else None,
        standard_name=entry.standard_name if entry is not None else None,
        raw_value=row.raw_value,
        raw_unit=row.raw_unit,
        normalized_value=row.normalized_value,
        normalized_unit=row.normalized_unit,
        reference_range=row.raw_reference_range,
        confidence=row.confidence,
        flag=row.flag,
        derived_mark=derive_mark(row.flag, row.raw_value, row.raw_reference_range),
        doctor_mark=row.doctor_mark,
        doctor_note=row.doctor_note,
        doctor_marked_by=row.doctor_marked_by,
        doctor_marked_by_name=(
            user_names.get(row.doctor_marked_by) if row.doctor_marked_by else None
        ),
        doctor_marked_at=row.doctor_marked_at,
        source_task_id=task.id,
        source_file_name=file.original_filename,
        state_usage=usage,
    )


def _user_names(db: Session, rows: list[OcrIndicator]) -> dict[int, str]:
    ids = {r.doctor_marked_by for r in rows if r.doctor_marked_by is not None}
    if not ids:
        return {}
    found = db.scalars(select(User).where(User.id.in_(ids))).all()
    return {u.id: u.display_name for u in found}


def _summary(rows: list[IndicatorMarkRowOut]) -> dict[str, int]:
    counts = {
        "total": len(rows),
        "normal": 0,
        "borderline": 0,
        "abnormal": 0,
        "low_confidence": 0,
        "unrecognized": 0,
        "not_comparable": 0,
        "doctor_marked": 0,
    }
    for r in rows:
        counts[r.derived_mark] += 1
        if r.doctor_mark is not None:
            counts["doctor_marked"] += 1
    return counts


def get_case_indicators(db: Session, case: AnalysisCase) -> CaseIndicatorsOut:
    """案例级指标标记汇总（仅 calculable 任务行；待校验任务计数引导）。"""
    triples = _fetch_rows(db, case.id)
    usage = _state_usage_by_row(db, case.id)
    names = _user_names(db, [row for row, _, _ in triples])
    rows_out = [
        _row_out(row, task, file, usage.get(row.id, []), names)
        for row, task, file in triples
    ]

    tasks = db.scalars(
        select(OcrTask)
        .join(ReportFile, OcrTask.file_id == ReportFile.id)
        .where(ReportFile.analysis_case_id == case.id)
    ).all()
    state_calculated = (
        db.scalar(
            select(StateRuleExecution.id)
            .where(StateRuleExecution.case_id == case.id)
            .limit(1)
        )
        is not None
    )

    return CaseIndicatorsOut(
        case_id=case.id,
        case_name=case.name,
        borderline_rule=BorderlineRuleOut(
            ratio=BORDERLINE_RATIO_DEMO, is_demo=True, note=BORDERLINE_RULE_NOTE
        ),
        calculable_task_count=sum(
            1 for t in tasks if t.status == STATUS_CALCULABLE
        ),
        pending_review_task_count=sum(
            1
            for t in tasks
            if t.status in (STATUS_PENDING, STATUS_PARSING, STATUS_WAITING_REVIEW)
        ),
        state_calculated=state_calculated,
        summary=_summary(rows_out),
        rows=rows_out,
    )


def set_doctor_mark(
    db: Session,
    user: User,
    case: AnalysisCase,
    row_id: int,
    mark: str,
    note: str | None,
) -> IndicatorMarkRowOut:
    """医生覆盖标注：三态 + 备注，留痕人/时间；算法派生与 flag 不动（分存）。"""
    triple = _fetch_rows(db, case.id, row_id=row_id, calculable_only=False)
    if not triple:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)
    row, task, file = triple[0]
    if task.status != STATUS_CALCULABLE:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "conflict",
                "message": "仅已确认可计算任务的指标行可标注：请先在「OCR 校验」完成处置与确认",
            },
        )
    row.doctor_mark = mark
    row.doctor_note = note
    row.doctor_marked_by = user.id
    row.doctor_marked_at = datetime.now(UTC)
    db.commit()
    db.refresh(row)

    usage = _state_usage_by_row(db, case.id)
    names = _user_names(db, [row])
    return _row_out(row, task, file, usage.get(row.id, []), names)
