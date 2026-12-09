"""应用工厂。启动：uv run uvicorn app.main:app --reload"""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.ai.observability import init_observability, shutdown_observability
from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.errors import register_exception_handlers
from app.core.static import mount_spa


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    init_observability()
    try:
        yield
    finally:
        shutdown_observability()


def create_app() -> FastAPI:
    settings = get_settings()
    settings.validate_runtime()
    app = FastAPI(
        title="HSSM API",
        version="0.1.0",
        docs_url="/docs",
        description="HSSM V1.0 后端接口（G1 登录/客户/案例；G2 上传/OCR 任务；G3 人工校验/指标标准化）",
        lifespan=_lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    register_exception_handlers(app)
    app.include_router(api_router)
    # G11 内测同源部署：STATIC_DIST_DIR 指向前端构建产物时由后端托管 SPA
    # （挂载在 API 路由之后，不遮蔽 /api/v1 与 /public；未设置零行为变化）
    if settings.static_dist_dir:
        mount_spa(app, settings.static_dist_dir)
    return app


app = create_app()
