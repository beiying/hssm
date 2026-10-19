from datetime import datetime
from typing import Any

from pydantic import BaseModel


class OcrTaskOut(BaseModel):
    id: int
    file_id: int
    status: str
    engine: str
    is_demo: bool
    result: dict[str, Any] | None
    error: str | None
    started_at: datetime | None
    finished_at: datetime | None
    created_at: datetime

    model_config = {"from_attributes": True}
