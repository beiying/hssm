from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.base import get_db
from app.models.indicator_dictionary import IndicatorDictionary
from app.models.user import User
from app.schemas.indicator import IndicatorDictionaryListOut, IndicatorDictionaryOut

router = APIRouter(tags=["indicators"])


@router.get("/indicator-dictionary", response_model=IndicatorDictionaryListOut)
def list_indicator_dictionary(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> IndicatorDictionaryListOut:
    """标准指标字典（只读）。D02 未交付：当前全部为 is_demo 演示夹具。"""
    entries = list(
        db.scalars(
            select(IndicatorDictionary).order_by(
                IndicatorDictionary.category, IndicatorDictionary.code
            )
        ).all()
    )
    return IndicatorDictionaryListOut(
        items=[IndicatorDictionaryOut.model_validate(e) for e in entries],
        total=len(entries),
    )
