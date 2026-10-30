"""G11：SPA 静态托管（内测同源部署，uvicorn 单端口同时服务 API 与前端构建产物）。

挂载在 "/" 且位于 API 路由之后：/api/v1/* 与 /public/* 优先命中既有路由，
其余路径按静态文件处理；未命中文件的路径（如 /risk 深链）回退 index.html，
由前端路由接管——刷新/直接输入深链不 404。
"""
from fastapi import FastAPI
from starlette.exceptions import HTTPException
from starlette.staticfiles import StaticFiles


class SPAStaticFiles(StaticFiles):
    """静态文件 + SPA history 路由回退：文件未命中（404）时返回 index.html。

    StaticFiles 对未命中路径 raise HTTPException(404)（非返回 404 响应），
    故在此捕获后回退。
    """

    async def get_response(self, path: str, scope):
        try:
            return await super().get_response(path, scope)
        except HTTPException as exc:
            if exc.status_code != 404:
                raise
            return await super().get_response("index.html", scope)


def mount_spa(app: FastAPI, dist_dir: str) -> None:
    """挂载前端构建产物；须在 include_router 之后调用（API 路由优先）。"""
    app.mount("/", SPAStaticFiles(directory=dist_dir, html=True), name="spa")
