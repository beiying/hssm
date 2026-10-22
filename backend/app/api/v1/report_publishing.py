"""G10 医生端报告 API：生成 / 查询 / 发布 / H5 链接轮换。

发布门禁（AI 硬门禁+整体审核，2026-10-22 用户拍板）在 service 层校验；
审计事件：report_generated / report_published / report_h5_link_regenerated。
"""
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.audit import logger as audit
from app.db.base import get_db
from app.models.user import User
from app.schemas.report_publishing import (
    H5LinkResultOut,
    PublishIn,
    ReportOut,
)
from app.services import report_service
from app.services.case_service import get_case_for_user

router = APIRouter(tags=["report-publishing"])


def _get_case_for_user(db: Session, user: User, case_id: int):
    case = get_case_for_user(db, user, case_id)
    if case is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)
    return case


def _report_out(db: Session, case, latest=None, token: str | None = None) -> ReportOut:
    data = report_service.get_case_report(db, case)
    if latest is not None:
        data["latest"] = report_service.latest_out(latest, token=token)
    return ReportOut(
        case_id=data["case_id"],
        case_name=data["case_name"],
        generated=data["generated"],
        versions=data["versions"],
        latest=data["latest"],
        gate=data["gate"],
        publishable=data["publishable"],
        template=data["template"],
    )


@router.post("/cases/{case_id}/report/generate", response_model=ReportOut)
def generate_report(
    case_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ReportOut:
    """生成报告草稿（draft 同版本号可覆盖重建；发布后递增版本号）。"""
    case = _get_case_for_user(db, current_user, case_id)
    row = report_service.generate_report(db, current_user, case)
    audit.record(
        db,
        event_type=audit.EVENT_REPORT_GENERATED,
        user_id=current_user.id,
        entity_type="analysis_case",
        entity_id=case.id,
        meta={"case_id": case.id, "version_no": row.version_no},
        request=request,
    )
    return _report_out(db, case, latest=row)


@router.get("/cases/{case_id}/report", response_model=ReportOut)
def get_report(
    case_id: int,
    version_no: int | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ReportOut:
    """版本列表 + 内容（默认最新；?version_no= 切换历史版本）+ 门禁清单。"""
    case = _get_case_for_user(db, current_user, case_id)
    data = report_service.get_case_report(db, case, version_no=version_no)
    return ReportOut(
        case_id=data["case_id"],
        case_name=data["case_name"],
        generated=data["generated"],
        versions=data["versions"],
        latest=data["latest"],
        gate=data["gate"],
        publishable=data["publishable"],
        template=data["template"],
    )


@router.post("/cases/{case_id}/report/publish", response_model=ReportOut)
def publish_report(
    case_id: int,
    payload: PublishIn,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ReportOut:
    """发布：门禁校验 → 不可变版本 + AI published 层 + PDF + H5 链接。"""
    case = _get_case_for_user(db, current_user, case_id)
    row = report_service.publish_report(db, current_user, case, payload.doctor_review_note.strip())
    audit.record(
        db,
        event_type=audit.EVENT_REPORT_PUBLISHED,
        user_id=current_user.id,
        entity_type="analysis_case",
        entity_id=case.id,
        meta={
            "case_id": case.id,
            "version_no": row.version_no,
            "report_version_id": row.id,
            "pdf_bytes": getattr(row, "_pdf_size", None),
            "doctor_review_note": row.doctor_review_note,
        },
        request=request,
    )
    token = _active_token(row)
    return _report_out(db, case, latest=row, token=token)


@router.post("/cases/{case_id}/report/h5-link", response_model=H5LinkResultOut)
def regenerate_h5_link(
    case_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> H5LinkResultOut:
    """重新生成最新已发布版本的客户 H5 链接（旧链接立即失效）。"""
    case = _get_case_for_user(db, current_user, case_id)
    row = report_service.regenerate_h5_link(db, current_user, case)
    token = getattr(row, "_h5_token")
    audit.record(
        db,
        event_type=audit.EVENT_REPORT_H5_LINK_REGENERATED,
        user_id=current_user.id,
        entity_type="analysis_case",
        entity_id=case.id,
        meta={"case_id": case.id, "version_no": row.version_no},
        request=request,
    )
    return H5LinkResultOut(
        token=token,
        url_path=f"/h5/report/{token}",
        expires_at=row.h5_token_expires_at,
    )


def _active_token(row) -> str | None:
    """发布响应回传刚签发的 token（不入库、不进 GET 列表）。"""
    return getattr(row, "_h5_token", None)
