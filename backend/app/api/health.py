from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.errors import error_body

router = APIRouter()


@router.get("/health/live")
def live() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/health/ready")
def ready(request: Request):
    try:
        with request.app.state.engine.connect() as connection:
            connection.execute(text("SELECT 1"))
            migration = connection.execute(
                text("SELECT version_num FROM alembic_version LIMIT 1")
            ).scalar_one_or_none()
        if migration is None:
            raise RuntimeError("database migrations are missing")
    except Exception:
        return JSONResponse(
            status_code=503,
            content=error_body("not_ready", "Database is unavailable or migrations are missing"),
        )
    return {"status": "ok", "database": "ready", "migration": migration}
