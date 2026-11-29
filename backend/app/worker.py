from __future__ import annotations

import logging
import os
import time
from collections.abc import Callable
from urllib.parse import urlsplit
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.auth import hash_runtime_secret
from app.config import Settings
from app.db import make_engine, make_session_factory
from app.models import RuntimeToken
from app.services.jobs import (
    build_job_spec,
    claim_next_job,
    finish_job,
    job_cancelled,
    persist_worker_run,
    report_job_progress,
)

logger = logging.getLogger(__name__)
_LEASE_SECONDS = 600


class WorkerConfigurationError(RuntimeError):
    def __init__(self, code: str, message: str):
        self.code = code
        super().__init__(message)


def make_runtime_factory(settings: Settings) -> Callable[[], object] | None:
    if not settings.benchmark_enabled:
        return None

    def create_runtime():
        if not settings.gemini_api_key or not settings.gemini_model:
            raise WorkerConfigurationError(
                "benchmark_provider_unconfigured", "Gemini provider is not configured"
            )
        if not settings.benchmark_runtime_token:
            raise WorkerConfigurationError(
                "benchmark_runtime_unconfigured", "Scoped worker runtime token is missing"
            )
        from heimdall import Client
        from support_agent import SupportAgentRuntime
        from support_agent.provider import GeminiProvider

        url = urlsplit(settings.runtime_api_url)
        sandbox_http_origin = None
        if url.scheme == "http" and url.hostname == "api" and url.port == 8002:
            sandbox_http_origin = "http://api:8002"
        client = Client(
            base_url=settings.runtime_api_url,
            runtime_token=settings.benchmark_runtime_token,
            flagsmith_api_url=settings.flagsmith_api_url,
            flagsmith_environment_key=settings.benchmark_flagsmith_staging_env_key,
            flagsmith_events_url=settings.flagsmith_events_url,
            sandbox_http_origin=sandbox_http_origin,
        )
        return SupportAgentRuntime(
            client=client,
            provider=GeminiProvider(api_key=settings.gemini_api_key),
        )

    return create_runtime


def run_one_job(
    factory: sessionmaker,
    runtime_factory: Callable[[], object],
    worker_id: str,
    settings: Settings | None = None,
) -> bool:
    job_id = claim_next_job(factory, worker_id, lease_seconds=_LEASE_SECONDS)
    if job_id is None:
        return False
    try:
        with factory() as session:
            spec = build_job_spec(session, job_id)
        if settings is not None:
            _validate_job_runtime(factory, settings, spec)
        from experiments.harness.worker import make_run_job

        run_job = make_run_job(runtime_factory)
        run_job(
            str(job_id),
            spec,
            lambda payload: persist_worker_run(factory, dict(payload)),
            lambda completed, total, attempted: report_job_progress(
                factory,
                job_id,
                completed,
                total,
                attempted,
                lease_seconds=_LEASE_SECONDS,
            ),
            lambda: job_cancelled(factory, job_id),
        )
    except Exception as exc:
        error_code = getattr(exc, "code", None)
        if not isinstance(error_code, str) or not error_code:
            error_code = "worker_failed"
        logger.error("Benchmark job failed: job_id=%s code=%s", job_id, error_code)
        finish_job(factory, job_id, "failed", error_code)
    else:
        finish_job(factory, job_id, "completed")
    return True


def run_forever(
    factory: sessionmaker,
    settings: Settings,
    *,
    worker_id: str | None = None,
    runtime_factory: Callable[[], object] | None = None,
) -> None:
    runtime_builder = runtime_factory or make_runtime_factory(settings)
    if runtime_builder is None:
        logger.info("Benchmark worker idle: execution is disabled or unconfigured")
        while True:
            time.sleep(5)
    worker_name = worker_id or f"worker-{uuid4()}"
    while True:
        if not run_one_job(factory, runtime_builder, worker_name, settings):
            time.sleep(1)


def _validate_job_runtime(factory: sessionmaker, settings: Settings, spec: dict) -> None:
    if not settings.gemini_api_key or not settings.gemini_model:
        raise WorkerConfigurationError(
            "benchmark_provider_unconfigured", "Gemini provider is not configured"
        )
    if not settings.benchmark_runtime_token:
        raise WorkerConfigurationError(
            "benchmark_runtime_unconfigured", "Scoped worker runtime token is missing"
        )
    control_model = spec["control"]["manifest"]["model"]["name"]
    treatment_model = spec["treatment"]["manifest"]["model"]["name"]
    if {control_model, treatment_model} != {settings.gemini_model}:
        raise WorkerConfigurationError(
            "benchmark_model_mismatch", "Experiment releases do not use the configured model"
        )
    if spec["mode"] == "online" and not settings.benchmark_flagsmith_staging_env_key:
        raise WorkerConfigurationError(
            "benchmark_flagsmith_unconfigured", "Staging Flagsmith environment key is missing"
        )
    parsed = urlsplit(settings.runtime_api_url)
    if parsed.scheme == "http" and parsed.hostname not in {"localhost", "127.0.0.1", "::1"}:
        if parsed.hostname != "api" or parsed.port != 8002:
            raise WorkerConfigurationError(
                "benchmark_runtime_url_invalid",
                "Worker runtime URL must use HTTPS or private Compose",
            )
    token_hash = hash_runtime_secret(settings.benchmark_runtime_token)
    with factory() as session:
        token = session.scalar(
            select(RuntimeToken).where(
                RuntimeToken.token_hash == token_hash,
                RuntimeToken.agent_id == spec["agent_id"],
                RuntimeToken.environment_id == spec["environment_id"],
                RuntimeToken.revoked_at.is_(None),
            )
        )
    if token is None:
        raise WorkerConfigurationError(
            "benchmark_runtime_scope_invalid",
            "Worker runtime token is not active for this job scope",
        )


def main() -> None:
    logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))
    settings = Settings.from_env()
    engine = make_engine(settings.database_url)
    try:
        run_forever(make_session_factory(engine), settings)
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
