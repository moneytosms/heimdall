#!/usr/bin/env python3
"""Submit and poll one explicitly budgeted Heimdall benchmark request."""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request
from decimal import Decimal, InvalidOperation
from uuid import uuid4


ACTIVE = {"queued", "running"}
TERMINAL = {"completed", "failed", "cancelled"}


def fail(message: str, status: int = 1) -> None:
    print(f"ERROR: {message}", file=sys.stderr)
    raise SystemExit(status)


def integer(name: str, minimum: int = 1, maximum: int | None = None) -> int:
    raw = os.environ.get(name, "")
    try:
        value = int(raw)
    except ValueError:
        fail(f"{name} must be an integer")
    if value < minimum or (maximum is not None and value > maximum):
        interval = f"{minimum}..{maximum}" if maximum is not None else f">={minimum}"
        fail(f"{name} must be {interval}")
    return value


def request_json(
    url: str,
    token: str,
    method: str = "GET",
    body: dict | None = None,
    idempotency_key: str | None = None,
) -> dict:
    data = None if body is None else json.dumps(body).encode()
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    if idempotency_key is not None:
        headers["Idempotency-Key"] = idempotency_key
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            parsed = json.load(response)
    except urllib.error.HTTPError as error:
        fail(f"benchmark API returned HTTP {error.code}; response body hidden")
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as error:
        fail(f"benchmark API request failed ({type(error).__name__})")
    if not isinstance(parsed, dict):
        fail("benchmark API returned an unexpected response shape")
    return parsed


def progress_line(job: dict) -> tuple[str, int, int]:
    status = job.get("status")
    progress = job.get("progress")
    if status not in ACTIVE | TERMINAL or not isinstance(progress, dict):
        fail("benchmark API returned an unsupported job state")
    completed = progress.get("completed")
    total = progress.get("total")
    if not isinstance(completed, int) or not isinstance(total, int):
        fail("benchmark API returned invalid job progress")
    return status, completed, total


def cancel_job(base_url: str, experiment_id: str, job_id: str, token: str) -> None:
    url = f"{base_url}/api/v1/jobs/{job_id}/cancel"
    try:
        request_json(url, token, "POST", {}, idempotency_key=str(uuid4()))
    except SystemExit:
        print("Cancellation request failed; check the job state in Heimdall.", file=sys.stderr)
        return
    print("Cancellation requested; running work stops cooperatively.", file=sys.stderr)


def main() -> None:
    mode = os.environ.get("MODE", "")
    if mode not in {"offline", "online"}:
        fail("set MODE=offline or MODE=online")

    experiment_id = os.environ.get("EXPERIMENT_ID", "").strip()
    if not experiment_id:
        fail("set the exact seeded EXPERIMENT_ID")

    if os.environ.get("LIVE_APPROVED") != "YES":
        fail("benchmark jobs call a live model; set LIVE_APPROVED=YES only after approving the exact run and budget")
    if os.environ.get("HEIMDALL_BENCHMARK_ENABLED") != "true":
        fail("benchmark worker is disabled; explicitly enable HEIMDALL_BENCHMARK_ENABLED before startup")

    limit = integer("LIMIT")
    max_total_tokens = integer("MAX_TOTAL_TOKENS")
    max_provider_calls = integer("MAX_PROVIDER_CALLS")
    concurrency = integer("CONCURRENCY") if os.environ.get("CONCURRENCY") else 1
    if concurrency > 8:
        fail("CONCURRENCY must be 1..8")

    max_cost_raw = os.environ.get("MAX_COST_USD", "").strip()
    max_cost: float | None = None
    if max_cost_raw:
        try:
            decimal_cost = Decimal(max_cost_raw)
        except InvalidOperation:
            fail("MAX_COST_USD must be a non-negative decimal")
        if not decimal_cost.is_finite() or decimal_cost < 0:
            fail("MAX_COST_USD must be a non-negative decimal")
        max_cost = float(decimal_cost)

    token = os.environ.get("HEIMDALL_OPERATOR_TOKEN", "")
    if not token:
        fail("export HEIMDALL_OPERATOR_TOKEN for the local operator session")

    base_url = os.environ.get("HEIMDALL_API_ORIGIN", "http://127.0.0.1:8002").rstrip("/")
    try:
        seed = int(os.environ.get("SEED", "42"))
    except ValueError:
        fail("SEED must be an integer")
    request_body = {
        "confirm_live": True,
        "mode": mode,
        "limit": limit,
        "concurrency": concurrency,
        "max_total_tokens": max_total_tokens,
        "max_provider_calls": max_provider_calls,
        "max_cost_usd": max_cost,
        "seed": seed,
    }
    post_url = f"{base_url}/api/v1/experiments/{experiment_id}/jobs"
    idempotency_key = os.environ.get("IDEMPOTENCY_KEY", "").strip() or str(uuid4())
    if not idempotency_key or len(idempotency_key) > 200:
        fail("IDEMPOTENCY_KEY must contain 1..200 characters")
    print(f"Benchmark enqueue Idempotency-Key: {idempotency_key}", file=sys.stderr)
    job = request_json(
        post_url, token, "POST", request_body, idempotency_key=idempotency_key
    )
    job_id = job.get("id")
    if not isinstance(job_id, str) or not job_id:
        fail("benchmark API did not return a job ID")

    print(f"Job {job_id} queued ({mode}, limit={limit}, provider_calls<={max_provider_calls}, tokens<={max_total_tokens}).")
    wait_seconds = integer("MAX_WAIT_SECONDS") if os.environ.get("MAX_WAIT_SECONDS") else 3600
    deadline = time.monotonic() + wait_seconds
    previous: tuple[str, int, int] | None = None

    try:
        while time.monotonic() < deadline:
            job = request_json(f"{base_url}/api/v1/jobs/{job_id}", token)
            state = progress_line(job)
            if state != previous:
                print(f"Job {job_id}: {state[0]} ({state[1]}/{state[2]})")
                previous = state
            if state[0] in TERMINAL:
                if state[0] == "completed" and state[1] == state[2]:
                    print(f"Job {job_id} completed ({state[1]}/{state[2]} persisted runs).")
                    print(f"Read results with GET /api/v1/experiments/{experiment_id}/results?job_id={job_id}.")
                    return
                fail(f"job {job_id} ended with status={state[0]}, progress={state[1]}/{state[2]}; error details hidden")
            time.sleep(2)
    except KeyboardInterrupt:
        cancel_job(base_url, experiment_id, job_id, token)
        raise SystemExit(130)

    cancel_job(base_url, experiment_id, job_id, token)
    fail(f"job {job_id} exceeded MAX_WAIT_SECONDS={wait_seconds}")


if __name__ == "__main__":
    main()
