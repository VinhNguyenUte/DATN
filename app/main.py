import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.router import api_router
from app.core.config import get_settings
from app.ai.llm.base import LLMError
from app.ai.llm.litellm_client import kiem_tra_phu_thuoc
from app.core.exceptions import AppError

settings = get_settings()


@asynccontextmanager
async def lifespan(_: FastAPI):
    # Nạp LiteLLM ở thread riêng ngay khi khởi động (mất ~5s) để người dùng đầu tiên không phải chờ, và báo sớm nếu thiếu thư viện.
    async def _warmup() -> None:
        for van_de in await asyncio.to_thread(kiem_tra_phu_thuoc):
            logging.getLogger("app.ai").error("Cấu hình AI chưa đầy đủ: %s", van_de)

    task = asyncio.create_task(_warmup())
    yield
    task.cancel()


def create_app() -> FastAPI:
    app = FastAPI(title=settings.APP_NAME, version="0.3.0", debug=settings.DEBUG, lifespan=lifespan)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS if settings.CORS_ORIGINS else ["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(AppError)
    async def _xu_ly_loi_nghiep_vu(_: Request, exc: AppError) -> JSONResponse:
        return JSONResponse({"detail": exc.message, "code": exc.code}, status_code=exc.status_code, headers=exc.headers)

    @app.exception_handler(LLMError)
    async def _xu_ly_loi_llm(_: Request, exc: LLMError) -> JSONResponse:
        # Chi tiết kỹ thuật (có thể chứa thông tin nhà cung cấp) chỉ ghi log, người dùng nhận thông điệp chuẩn.
        logging.getLogger("app.ai").warning("LLM lỗi %s: %s", exc.code, exc)
        return JSONResponse({"detail": exc.message, "code": exc.code}, status_code=exc.status_code)

    @app.get("/health", tags=["Hệ thống"])
    async def health():
        return {"status": "ok"}

    app.include_router(api_router, prefix=settings.API_PREFIX)
    return app


app = create_app()
