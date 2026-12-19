from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.v1 import (
    admin,
    ai_analysis,
    auth,
    cases,
    customers,
    dashboard,
    indicators,
    interventions,
    knowledge,
    ocr,
    public_reports,
    report_publishing,
    reports,
    risk,
    state,
)
from app.db.base import get_db

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(admin.router)
api_router.include_router(auth.router)
api_router.include_router(customers.router)
api_router.include_router(cases.router)
api_router.include_router(dashboard.router)
api_router.include_router(reports.router)
api_router.include_router(ocr.router)
api_router.include_router(indicators.router)
api_router.include_router(state.router)
api_router.include_router(knowledge.router)
api_router.include_router(ai_analysis.router)
api_router.include_router(risk.router)
api_router.include_router(interventions.router)
api_router.include_router(report_publishing.router)
api_router.include_router(public_reports.router)


@api_router.get("/health", tags=["health"])
def health(db: Session = Depends(get_db)) -> dict:
    db.execute(text("SELECT 1"))
    return {"status": "ok"}
