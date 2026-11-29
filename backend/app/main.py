from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import Engine

from app.api.health import router as health_router
from app.config import Settings
from app.db import make_engine, make_session_factory
from app.errors import ApiError, error_body
from app.integrations.flagsmith import (
    EnvironmentSecretResolver,
    FlagsmithOperations,
    UnavailableFlagsmithOperations,
)
from app.integrations.flagsmith_native import FlagsmithNative


def create_app(
    settings: Settings | None = None,
    *,
    engine: Engine | None = None,
    flagsmith: FlagsmithOperations | None = None,
) -> FastAPI:
    resolved_settings = settings or Settings.from_env()
    resolved_engine = engine or make_engine(resolved_settings.database_url)
    app = FastAPI(title="Heimdall API", version="0.1.0")
    app.state.settings = resolved_settings
    app.state.engine = resolved_engine
    app.state.session_factory = make_session_factory(resolved_engine)
    app.state.flagsmith = (
        flagsmith if flagsmith is not None else _flagsmith_for_settings(resolved_settings)
    )

    from app.api.router import api_router

    app.include_router(health_router)
    app.include_router(api_router, prefix="/api/v1")

    @app.exception_handler(ApiError)
    async def api_error_handler(_: Request, exc: ApiError):
        return JSONResponse(
            status_code=exc.status_code,
            content=error_body(exc.code, exc.message, exc.details),
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(_: Request, exc: RequestValidationError):
        return JSONResponse(
            status_code=422,
            content=error_body(
                "validation_error",
                "Request validation failed",
                {
                    "errors": [
                        {"loc": list(item["loc"]), "type": item["type"], "message": item["msg"]}
                        for item in exc.errors()
                    ]
                },
            ),
        )

    @app.middleware("http")
    async def limit_request_size(request: Request, call_next):
        length = request.headers.get("content-length")
        if length is not None and length.isdigit() and int(length) > 1_048_576:
            return JSONResponse(
                status_code=413,
                content=error_body("request_too_large", "Request body exceeds 1 MiB"),
            )
        return await call_next(request)

    return app


def _flagsmith_for_settings(settings: Settings) -> FlagsmithOperations:
    if not settings.flagsmith_management_token_ref:
        return UnavailableFlagsmithOperations()
    return FlagsmithNative(
        settings.flagsmith_api_url,
        settings.flagsmith_management_token_ref,
        EnvironmentSecretResolver(),
        management_auth_scheme=settings.flagsmith_management_auth_scheme,
    )


app = create_app()
