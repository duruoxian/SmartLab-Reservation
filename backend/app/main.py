"""Application entry point."""

import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.core.database import ping
from app.core.exceptions import setup_exception_handlers
from app.core.logging import RequestIdMiddleware, configure_logging, get_logger
from app.core.response import response
from app.core.rules import SCAN_ENABLED
from app.core.security import TOKEN_HEADER
from app.jobs.scan import scan_loop
from app.routers.approval import router as approval_router
from app.routers.auth import router as auth_router
from app.routers.reservation import router as reservation_router
from app.routers.resource import router as resource_router
from app.services.user_service import initialize

configure_logging()
logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    initialize()
    scan_task = asyncio.create_task(scan_loop()) if SCAN_ENABLED else None
    logger.info("SmartLab API ready.")
    yield
    if scan_task is not None:
        scan_task.cancel()
        try:
            await scan_task
        except asyncio.CancelledError:
            pass


app = FastAPI(title="智约实验室设备预约系统", version="0.3.0", lifespan=lifespan)
setup_exception_handlers(app)
app.include_router(auth_router)
app.include_router(resource_router)
app.include_router(reservation_router)
app.include_router(approval_router)


@app.middleware("http")
async def session_headers(request: Request, call_next):
    result = await call_next(request)
    if request.url.path.startswith("/api/"):
        result.headers["Cache-Control"] = "no-store"
    if token := getattr(request.state, "next_token", None):
        result.headers[TOKEN_HEADER] = token
    return result


# 后添加的中间件位于最外层：请求 ID 覆盖包括异常处理在内的整个请求过程。
app.add_middleware(RequestIdMiddleware)


@app.get("/api/health", tags=["健康检查"])
def health() -> JSONResponse:
    if not ping():
        return JSONResponse(response({"status": "unavailable"}, "数据库暂不可用", code=503), status_code=503)
    return JSONResponse(response({"status": "ok", "version": app.version}))
