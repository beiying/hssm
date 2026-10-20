from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, Response, UploadFile, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_user_from_request
from app.audit import logger as audit
from app.core.security import create_file_token, decode_file_token
from app.db.base import get_db
from app.models.user import User
from app.schemas.report_file import OcrTaskBrief, ReportFileListOut, ReportFileOut
from app.services import case_service, ocr_task_service, report_file_service
from app.services.auth_service import get_user
from app.services.ocr_task_service import list_tasks_for_files
from app.storage import get_storage

router = APIRouter(tags=["reports"])


def _with_tasks(db: Session, files) -> list[ReportFileOut]:
    tasks = list_tasks_for_files(db, [f.id for f in files])
    out: list[ReportFileOut] = []
    for f in files:
        item = ReportFileOut.model_validate(f)
        if (task := tasks.get(f.id)) is not None:
            item.ocr_task = OcrTaskBrief.model_validate(task)
        out.append(item)
    return out


@router.post(
    "/reports/upload",
    response_model=ReportFileOut,
    status_code=status.HTTP_201_CREATED,
)
async def upload_report(
    request: Request,
    file: UploadFile = File(...),
    case_id: int = Form(...),
    notes: str | None = Form(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ReportFileOut:
    case = case_service.get_case_for_user(db, current_user, case_id)
    if case is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)
    report_file = report_file_service.create_file(db, current_user, case, file, notes)
    audit.record(
        db,
        event_type=audit.EVENT_FILE_UPLOADED,
        user_id=current_user.id,
        entity_type="report_file",
        entity_id=report_file.id,
        meta={
            "case_id": case.id,
            "filename": report_file.original_filename,
            "size": report_file.size,
            "checksum": report_file.checksum,
        },
        request=request,
    )
    db.refresh(report_file)
    return _with_tasks(db, [report_file])[0]


@router.get("/files/{file_id}", response_model=ReportFileOut)
def get_file(
    file_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ReportFileOut:
    report_file = report_file_service.get_file_for_user(db, current_user, file_id)
    if report_file is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)
    audit.record(
        db,
        event_type=audit.EVENT_FILE_VIEWED,
        user_id=current_user.id,
        entity_type="report_file",
        entity_id=report_file.id,
        request=request,
    )
    return _with_tasks(db, [report_file])[0]


@router.post("/files/{file_id}/content-token")
def create_file_content_token(
    file_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """签发短时效文件预览 token（iframe 场景无法携带 Authorization 头）。"""
    report_file = report_file_service.get_file_for_user(db, current_user, file_id)
    if report_file is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)
    token, expires_in = create_file_token(report_file.id, current_user.id)
    return {
        "token": token,
        "url": f"/api/v1/files/{report_file.id}/content?token={token}",
        "expires_in": expires_in,
    }


@router.get("/files/{file_id}/content")
def get_file_content(
    file_id: int,
    request: Request,
    token: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> Response:
    """输出原始文件流：接受 Bearer 头或短时效签名 token（与文件绑定）。"""
    if token is not None:
        decoded = decode_file_token(token)
        if decoded is None or decoded[1] != file_id:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED)
        user = get_user(db, decoded[0])
        if user is None or not user.is_active:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED)
    else:
        user = get_user_from_request(request, db)

    report_file = report_file_service.get_file_for_user(db, user, file_id)
    if report_file is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)

    content = get_storage().read(report_file.storage_key)
    audit.record(
        db,
        event_type=audit.EVENT_FILE_VIEWED,
        user_id=user.id,
        entity_type="report_file",
        entity_id=report_file.id,
        request=request,
    )
    return Response(
        content=content,
        media_type=report_file.mime,
        headers={
            "Content-Disposition": (
                f"inline; filename*=UTF-8''{quote(report_file.original_filename)}"
            ),
            "Cache-Control": "no-store",
        },
    )


@router.get("/cases/{case_id}/files", response_model=ReportFileListOut)
def list_case_files(
    case_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ReportFileListOut:
    if case_service.get_case_for_user(db, current_user, case_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)
    files = report_file_service.list_files_for_case(db, current_user, case_id)
    return ReportFileListOut(items=_with_tasks(db, files), total=len(files))


@router.get("/customers/{customer_id}/files", response_model=ReportFileListOut)
def list_customer_files(
    customer_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ReportFileListOut:
    files = report_file_service.list_files_for_customer(db, current_user, customer_id)
    return ReportFileListOut(items=_with_tasks(db, files), total=len(files))
