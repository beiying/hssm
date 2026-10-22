"""G10 报告发布 schemas（医生端 4 端点 + 客户公开 2 端点）。"""
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class GateItemOut(BaseModel):
    """发布门禁项：key 恒定四项；target 为前端跳转路径。"""

    key: str
    passed: bool
    message: str
    target: str


class ReportVersionBriefOut(BaseModel):
    id: int
    version_no: int
    status: str
    generated_by: int
    generated_at: datetime
    published_by: int | None
    published_at: datetime | None

    model_config = {"from_attributes": True}


class H5LinkOut(BaseModel):
    """客户 H5 链接：token 仅在签发/轮换响应中返回；GET 列表只给有效期。"""

    token: str | None = None
    url_path: str | None = None
    expires_at: datetime


class ReportLatestOut(BaseModel):
    id: int
    version_no: int
    status: str
    content: dict[str, Any]
    doctor_review_note: str | None
    generated_at: datetime
    published_at: datetime | None
    h5: H5LinkOut | None
    pdf_available: bool


class TemplateInfoOut(BaseModel):
    """模板诚实性标注：D09 未交付前为 V1.1 章节基线演示结构。"""

    is_demo: bool
    note: str


class ReportOut(BaseModel):
    case_id: int
    case_name: str
    generated: bool
    versions: list[ReportVersionBriefOut]
    latest: ReportLatestOut | None
    gate: list[GateItemOut]
    publishable: bool
    template: TemplateInfoOut


class PublishIn(BaseModel):
    """发布入参：医生审核意见必填（1~2000 字，入快照与审计）。"""

    doctor_review_note: str = Field(min_length=1, max_length=2000)


class H5LinkResultOut(BaseModel):
    token: str
    url_path: str
    expires_at: datetime


class PublicReportOut(BaseModel):
    """客户 H5 视图（公开 token 访问，无登录）：快照内容 + 演示标注。"""

    version_no: int
    status: str
    generated_at: datetime
    published_at: datetime | None
    content: dict[str, Any]
    disclaimer: str
    is_demo: bool
