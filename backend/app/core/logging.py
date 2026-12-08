"""日志配置：统一格式 + 请求 ID 中间件。日志只记录方法、路径与状态码，绝不记录请求头、请求体、令牌或口令。"""

import logging
import re
import sys
import time
import uuid
from contextvars import ContextVar

from starlette.datastructures import MutableHeaders
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.response import response

LOG_NAMESPACE = "smartlab"
REQUEST_ID_HEADER = "X-Request-Id"
_REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{8,64}$")

request_id_var: ContextVar[str] = ContextVar("smartlab_request_id", default="-")

logger = logging.getLogger(LOG_NAMESPACE)


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(f"{LOG_NAMESPACE}.{name}")


class _RequestIdFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_var.get()
        return True


def configure_logging(level: int = logging.INFO) -> None:
    root = logging.getLogger(LOG_NAMESPACE)
    if root.handlers:
        return
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter(
        "%(asctime)s %(levelname)-7s [%(request_id)s] %(name)s: %(message)s", "%Y-%m-%d %H:%M:%S",
    ))
    handler.addFilter(_RequestIdFilter())
    root.addHandler(handler)
    root.setLevel(level)


def _incoming_request_id(scope: Scope) -> str | None:
    for key, value in scope.get("headers") or ():
        if key == b"x-request-id":
            candidate = value.decode("latin-1")
            return candidate if _REQUEST_ID_PATTERN.match(candidate) else None
    return None


class RequestIdMiddleware:
    """为每个 HTTP 请求分配或透传 X-Request-Id，并随日志输出；请求结束时记录访问日志。"""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request_id = _incoming_request_id(scope) or uuid.uuid4().hex
        context_token = request_id_var.set(request_id)
        outcome = {"status": 500, "started": False}
        started = time.perf_counter()

        async def send_wrapper(message: Message) -> None:
            if message["type"] == "http.response.start":
                outcome["status"] = message["status"]
                outcome["started"] = True
                MutableHeaders(scope=message).append(REQUEST_ID_HEADER, request_id)
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        except Exception:
            logger.exception("Unhandled exception: %s %s", scope.get("method"), scope.get("path"))
            if outcome["started"]:
                raise
            error_response = JSONResponse(
                response(None, "服务器内部错误，请稍后重试", code=500),
                status_code=500,
                headers={"Cache-Control": "no-store"},
            )
            await error_response(scope, receive, send_wrapper)
        finally:
            logger.info("%s %s -> %s (%.0f ms)", scope.get("method"), scope.get("path"),
                        outcome["status"], (time.perf_counter() - started) * 1000)
            request_id_var.reset(context_token)
