"""G10 客户公开报告 API（签名 token，无登录态）。

客户无账号体系（PRD 4.2/5）：H5/PDF 经医生转发的签名链接访问，
token 绑定具体报告版本、7 天内可重复；导出审计（PRD 16 含「导出」）。
"""
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.audit import logger as audit
from app.db.base import get_db
from app.schemas.report_publishing import PublicReportOut
from app.services import report_service
from app.storage import get_storage

router = APIRouter(tags=["public-reports"])


def _resolve(db: Session, token: str):
    row = report_service.resolve_public_report(db, token)
    if row is None:
        # 统一 404：不区分无效/过期/已轮换，避免探测
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)
    return row


@router.get("/public/report-h5/{token}", response_model=PublicReportOut)
def get_public_report_h5(
    token: str,
    db: Session = Depends(get_db),
) -> PublicReportOut:
    """客户 H5 视图数据（八章节快照 + 演示标注；无 Authorization）。"""
    row = _resolve(db, token)
    return PublicReportOut(
        version_no=row.version_no,
        status=row.status,
        generated_at=row.generated_at,
        published_at=row.published_at,
        content=row.content,
        disclaimer=row.content["review"]["disclaimer"],
        is_demo=row.is_demo,
    )


@router.get("/public/report-pdf/{token}")
def get_public_report_pdf(
    token: str,
    request: Request,
    db: Session = Depends(get_db),
) -> Response:
    """客户 PDF 下载（对象存储字节流；导出审计留痕）。"""
    row = _resolve(db, token)
    if not row.pdf_storage_key:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)
    content = get_storage().read(row.pdf_storage_key)
    customer_name = row.content.get("customer", {}).get("name", "客户")
    filename = f"{customer_name}-健康报告-v{row.version_no}.pdf"
    audit.record(
        db,
        event_type=audit.EVENT_REPORT_PDF_EXPORTED,
        user_id=None,  # 客户侧 token 访问，无医生上下文
        entity_type="report_version",
        entity_id=row.id,
        meta={"case_id": row.case_id, "version_no": row.version_no},
        request=request,
    )
    return Response(
        content=content,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}",
            "Cache-Control": "no-store",
        },
    )
