"""统一错误响应：{"code": ..., "message": ...}。"""
from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

_ERROR_MESSAGE_OVERRIDES = {
    status.HTTP_401_UNAUTHORIZED: "未经授权或登录已过期",
    status.HTTP_403_FORBIDDEN: "无权访问",
    status.HTTP_404_NOT_FOUND: "资源不存在",
    status.HTTP_409_CONFLICT: "资源冲突",
    status.HTTP_422_UNPROCESSABLE_CONTENT: "请求参数不合法",
}

_ERROR_CODES = {
    status.HTTP_400_BAD_REQUEST: "bad_request",
    status.HTTP_401_UNAUTHORIZED: "unauthorized",
    status.HTTP_403_FORBIDDEN: "forbidden",
    status.HTTP_404_NOT_FOUND: "not_found",
    status.HTTP_409_CONFLICT: "conflict",
    status.HTTP_422_UNPROCESSABLE_CONTENT: "validation_error",
    status.HTTP_500_INTERNAL_SERVER_ERROR: "internal_error",
}


def error_body(code: str, message: str, details: Any = None) -> dict:
    body: dict = {"code": code, "message": message}
    if details is not None:
        body["details"] = details
    return body


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(
        request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        message = _ERROR_MESSAGE_OVERRIDES.get(exc.status_code)
        code = _ERROR_CODES.get(exc.status_code, f"http_{exc.status_code}")
        # detail 为 dict 时允许业务侧给出更具体的 message/code（如门禁拒绝原因）
        # 与 details 附加信息（如发布门禁清单，G10；不提供则响应体与既往完全一致）
        details = None
        if isinstance(exc.detail, dict):
            message = exc.detail.get("message", message)
            code = exc.detail.get("code", code)
            details = exc.detail.get("details")
        elif message is None:
            message = str(exc.detail)
        return JSONResponse(
            status_code=exc.status_code,
            content=error_body(code, message, details),
            headers=getattr(exc, "headers", None),
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        details = [
            {
                "field": ".".join(str(p) for p in err["loc"][1:]),
                "message": err["msg"],
            }
            for err in exc.errors()
        ]
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content=error_body("validation_error", "请求参数不合法", details),
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=error_body("internal_error", "服务器内部错误"),
        )
