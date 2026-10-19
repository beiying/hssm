from datetime import datetime

from pydantic import BaseModel


class OcrTaskBrief(BaseModel):
    id: int
    status: str
    engine: str
    is_demo: bool
    error: str | None

    model_config = {"from_attributes": True}


class ReportFileOut(BaseModel):
    id: int
    analysis_case_id: int
    original_filename: str
    mime: str
    size: int
    checksum: str
    notes: str | None
    created_at: datetime
    ocr_task: OcrTaskBrief | None = None

    model_config = {"from_attributes": True}


class ReportFileListOut(BaseModel):
    items: list[ReportFileOut]
    total: int
