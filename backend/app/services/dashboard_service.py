"""工作台统计：只聚合当前用户名下真实业务数据。"""
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.ai_analysis_task import ANALYSIS_FULL, AiAnalysisTask
from app.models.analysis_case import AnalysisCase
from app.models.customer import Customer
from app.models.ocr_indicator import FLAG_LOW_CONFIDENCE, OcrIndicator
from app.models.ocr_task import (
    STATUS_CALCULABLE,
    STATUS_CANCELLED,
    STATUS_CONFIRMED,
    STATUS_FAILED,
    STATUS_PARSING,
    STATUS_PENDING,
    STATUS_WAITING_REVIEW,
    OcrTask,
)
from app.models.report_file import ReportFile
from app.models.report_version import STATUS_DRAFT, STATUS_PUBLISHED, ReportVersion
from app.models.user import User
from app.schemas.dashboard import (
    DashboardAiStatusCounts,
    DashboardDailyCount,
    DashboardLatestCase,
    DashboardOcrStatusCounts,
    DashboardOut,
    DashboardPendingTask,
    DashboardRecentCustomer,
)

_TZ = ZoneInfo("Asia/Shanghai")
_PENDING_OCR = (
    STATUS_PENDING,
    STATUS_PARSING,
    STATUS_WAITING_REVIEW,
    STATUS_FAILED,
)
_OCR_STATUSES = (
    STATUS_PENDING,
    STATUS_PARSING,
    STATUS_WAITING_REVIEW,
    STATUS_CONFIRMED,
    STATUS_CALCULABLE,
    STATUS_FAILED,
    STATUS_CANCELLED,
)
_AI_STATUSES = ("pending", "running", "succeeded", "failed", "cancelled", "expired")
_RECENT_LIMIT = 8
_TASK_LIMIT = 8
_DAILY_DAYS = 14


def _as_local(value: datetime) -> datetime:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(_TZ)


def _local_today() -> date:
    return datetime.now(_TZ).date()


def get_dashboard(db: Session, user: User) -> DashboardOut:
    today = _local_today()
    week_ago = datetime.now(timezone.utc) - timedelta(days=7)

    customers = list(
        db.scalars(
            select(Customer)
            .where(Customer.created_by == user.id)
            .order_by(Customer.created_at.desc())
        ).all()
    )
    customer_total = len(customers)
    weekly_new = sum(1 for c in customers if c.created_at >= week_ago)

    ocr_rows = list(
        db.execute(
            select(OcrTask, ReportFile, AnalysisCase, Customer)
            .join(ReportFile, OcrTask.file_id == ReportFile.id)
            .join(AnalysisCase, ReportFile.analysis_case_id == AnalysisCase.id)
            .join(Customer, AnalysisCase.customer_id == Customer.id)
            .where(AnalysisCase.created_by == user.id)
        ).all()
    )

    ocr_status = Counter(task.status for task, *_ in ocr_rows)
    pending_reports = sum(ocr_status[status] for status in _PENDING_OCR)
    uploaded_today = sum(
        1 for task, *_ in ocr_rows if _as_local(task.created_at).date() == today
    )
    waiting_ids = [
        task.id for task, *_ in ocr_rows if task.status == STATUS_WAITING_REVIEW
    ]
    low_confidence_rows = 0
    if waiting_ids:
        low_confidence_rows = int(
            db.scalar(
                select(func.count(OcrIndicator.id)).where(
                    OcrIndicator.ocr_task_id.in_(waiting_ids),
                    OcrIndicator.flag == FLAG_LOW_CONFIDENCE,
                )
            )
            or 0
        )

    daily_start = today - timedelta(days=_DAILY_DAYS - 1)
    daily_map = {daily_start + timedelta(days=i): 0 for i in range(_DAILY_DAYS)}
    for task, *_ in ocr_rows:
        day = _as_local(task.created_at).date()
        if day in daily_map:
            daily_map[day] += 1

    report_rows = list(
        db.execute(
            select(ReportVersion, AnalysisCase, Customer)
            .join(AnalysisCase, ReportVersion.case_id == AnalysisCase.id)
            .join(Customer, AnalysisCase.customer_id == Customer.id)
            .where(AnalysisCase.created_by == user.id)
        ).all()
    )
    pending_report_review = sum(
        1 for version, *_ in report_rows if version.status == STATUS_DRAFT
    )
    published_reports = sum(
        1 for version, *_ in report_rows if version.status == STATUS_PUBLISHED
    )

    ai_rows = list(
        db.execute(
            select(AiAnalysisTask, AnalysisCase, Customer)
            .join(AnalysisCase, AiAnalysisTask.case_id == AnalysisCase.id)
            .join(Customer, AnalysisCase.customer_id == Customer.id)
            .where(
                AnalysisCase.created_by == user.id,
                AiAnalysisTask.analysis_type == ANALYSIS_FULL,
            )
        ).all()
    )
    ai_status = Counter(task.status for task, *_ in ai_rows)

    pending_tasks: list[DashboardPendingTask] = []
    for task, report_file, case, customer in ocr_rows:
        if task.status == STATUS_WAITING_REVIEW:
            pending_tasks.append(
                DashboardPendingTask(
                    kind="ocr_review",
                    title=f"OCR 校验 · {customer.name} · {report_file.original_filename}",
                    customer_id=customer.id,
                    customer_name=customer.name,
                    case_id=case.id,
                    case_name=case.name,
                    task_id=task.id,
                    created_at=task.created_at,
                )
            )
        elif task.status == STATUS_FAILED:
            pending_tasks.append(
                DashboardPendingTask(
                    kind="ocr_failed",
                    title=f"报告解析 · {customer.name} · {report_file.original_filename}",
                    customer_id=customer.id,
                    customer_name=customer.name,
                    case_id=case.id,
                    case_name=case.name,
                    task_id=task.id,
                    created_at=task.created_at,
                )
            )
    for version, case, customer in report_rows:
        if version.status == STATUS_DRAFT:
            pending_tasks.append(
                DashboardPendingTask(
                    kind="report_review",
                    title=f"报告审核 · {customer.name} · V{version.version_no} 草稿",
                    customer_id=customer.id,
                    customer_name=customer.name,
                    case_id=case.id,
                    case_name=case.name,
                    task_id=version.id,
                    created_at=version.generated_at,
                )
            )
    for task, case, customer in ai_rows:
        if task.status == "failed":
            pending_tasks.append(
                DashboardPendingTask(
                    kind="ai_failed",
                    title=f"AI 分析 · {customer.name} · {case.name}",
                    customer_id=customer.id,
                    customer_name=customer.name,
                    case_id=case.id,
                    case_name=case.name,
                    task_id=task.id,
                    created_at=task.created_at,
                )
            )
    pending_tasks.sort(key=lambda item: item.created_at, reverse=True)
    pending_tasks = pending_tasks[:_TASK_LIMIT]

    latest_cases: dict[int, AnalysisCase] = {}
    if customers:
        cases = list(
            db.scalars(
                select(AnalysisCase)
                .where(AnalysisCase.created_by == user.id)
                .order_by(AnalysisCase.created_at.desc())
            ).all()
        )
        for case in cases:
            latest_cases.setdefault(case.customer_id, case)

    recent_customers = [
        DashboardRecentCustomer(
            id=customer.id,
            name=customer.name,
            gender=customer.gender,
            created_at=customer.created_at,
            latest_case=(
                DashboardLatestCase(
                    id=latest_cases[customer.id].id,
                    name=latest_cases[customer.id].name,
                    status=latest_cases[customer.id].status,
                )
                if customer.id in latest_cases
                else None
            ),
        )
        for customer in customers[:_RECENT_LIMIT]
    ]

    return DashboardOut(
        customer_total=customer_total,
        weekly_new=weekly_new,
        pending_reports=pending_reports,
        uploaded_today=uploaded_today,
        ocr_waiting_review=ocr_status[STATUS_WAITING_REVIEW],
        ocr_low_confidence_rows=low_confidence_rows,
        pending_report_review=pending_report_review,
        published_reports=published_reports,
        ocr_total=len(ocr_rows),
        ocr_status_counts=DashboardOcrStatusCounts(
            **{status: ocr_status[status] for status in _OCR_STATUSES}
        ),
        ocr_daily=[
            DashboardDailyCount(date=day, count=daily_map[day])
            for day in sorted(daily_map)
        ],
        ai_status_counts=DashboardAiStatusCounts(
            **{status: ai_status[status] for status in _AI_STATUSES}
        ),
        pending_tasks=pending_tasks,
        recent_customers=recent_customers,
    )
