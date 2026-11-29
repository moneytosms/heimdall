FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PYTHONPATH=/app:/app/backend:/app/packages/sdk/src:/app/examples/support-agent/src

WORKDIR /app
RUN pip install --no-cache-dir uv

COPY backend/pyproject.toml backend/uv.lock /app/backend/
COPY backend/app /app/backend/app
COPY backend/migrations /app/backend/migrations
COPY backend/alembic.ini /app/backend/alembic.ini
COPY experiments /app/experiments
COPY packages/sdk/src /app/packages/sdk/src
COPY examples/support-agent/src /app/examples/support-agent/src

WORKDIR /app/backend
RUN uv sync --project /app/backend --locked --no-dev \
    && /opt/venv/bin/python -c "import flagsmith"

CMD ["uv", "run", "--project", "/app/backend", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8002"]
