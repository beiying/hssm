from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.audit import logger as audit
from app.db.base import get_db
from app.models.user import User
from app.schemas.report_file import OcrTaskBrief, ReportFileListOut, ReportFileOut
from app.services import case_service, ocr_task_service, report_file_service
from app.services.ocr_task_service import list_tasks_for_files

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
