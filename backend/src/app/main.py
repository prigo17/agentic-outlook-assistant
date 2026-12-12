"""FastAPI application factory and the module-level app served by uvicorn.

``create_app`` accepts an optional gateway and clock so tests can inject fakes.
Production defaults are ``create_llm_gateway()`` (mock unless configured) and
``SystemClock()``. Error responses carry only a fixed code: exception messages,
email text, model output and provider details are never returned.
"""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from src.app.routes import router
from src.app.services.clock import Clock, SystemClock
from src.app.services.llm.factory import create_llm_gateway
from src.app.services.llm.gateway import LLMError, LLMGateway

ALLOWED_ORIGINS = ["http://localhost:5173", "http://127.0.0.1:5173"]
ALLOWED_METHODS = ["GET", "POST"]
ALLOWED_HEADERS = ["Content-Type"]


async def _request_invalid(_request: Request, _exc: RequestValidationError) -> JSONResponse:
    # Deliberately generic: validation details would echo rejected email content.
    return JSONResponse(status_code=422, content={"detail": {"code": "request_invalid"}})


async def _llm_error(_request: Request, exc: Exception) -> JSONResponse:
    # Only the class-level code and status are used; the message is never returned.
    assert isinstance(exc, LLMError)
    return JSONResponse(status_code=exc.status_code, content={"detail": {"code": exc.code}})


def create_app(
    gateway: LLMGateway | None = None,
    clock: Clock | None = None,
) -> FastAPI:
    app = FastAPI(title="SigMint", version="0.1.0")

    app.state.gateway = gateway if gateway is not None else create_llm_gateway()
    app.state.clock = clock if clock is not None else SystemClock()

    app.add_middleware(
        CORSMiddleware,
        allow_origins=ALLOWED_ORIGINS,
        allow_methods=ALLOWED_METHODS,
        allow_headers=ALLOWED_HEADERS,
        allow_credentials=False,
    )
    app.add_exception_handler(RequestValidationError, _request_invalid)
    app.add_exception_handler(LLMError, _llm_error)

    app.include_router(router)

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
