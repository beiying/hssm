from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel


class DashboardOcrStatusCounts(BaseModel):
    pending: int = 0
    parsing: int = 0
    waiting_review: int = 0
    confirmed: int = 0
    calculable: int = 0
    failed: int = 0
    cancelled: int = 0


class DashboardAiStatusCounts(BaseModel):
    pending: int = 0
    running: int = 0
    succeeded: int = 0
    failed: int = 0
    cancelled: int = 0
    expired: int = 0


class DashboardDailyCount(BaseModel):
    date: date
    count: int


class DashboardLatestCase(BaseModel):
    id: int
    name: str
    status: str


class DashboardRecentCustomer(BaseModel):
    id: int
    name: str
    gender: str | None
    created_at: datetime
    latest_case: DashboardLatestCase | None = None


DashboardTaskKind = Literal["ocr_review", "ocr_failed", "report_review", "ai_failed"]


class DashboardPendingTask(BaseModel):
    kind: DashboardTaskKind
    title: str
    customer_id: int
    customer_name: str
    case_id: int
    case_name: str
    task_id: int | None = None
    created_at: datetime


class DashboardOut(BaseModel):
    customer_total: int
    weekly_new: int
    pending_reports: int
    uploaded_today: int
    ocr_waiting_review: int
    ocr_low_confidence_rows: int
    pending_report_review: int
    published_reports: int
    ocr_total: int
    ocr_status_counts: DashboardOcrStatusCounts
    ocr_daily: list[DashboardDailyCount]
    ai_status_counts: DashboardAiStatusCounts
    pending_tasks: list[DashboardPendingTask]
    recent_customers: list[DashboardRecentCustomer]
