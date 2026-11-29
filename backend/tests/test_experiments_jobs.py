import json
from dataclasses import replace
from pathlib import Path
from uuid import UUID

from sqlalchemy import select

from app.auth import hash_runtime_secret
from app.models import DatasetTask, Job, Release, Run, RuntimeToken
from app.services.common import canonical_hash
from app.services.jobs import claim_next_job, persist_worker_run


def _create_experiment(client, operator_headers):
    agent = client.post(
        "/api/v1/agents",
        headers={**operator_headers, "Idempotency-Key": "agent-for-job"},
        json={"slug": "support-agent", "name": "Support agent", "supported_capabilities": []},
    ).json()
    root = Path(__file__).resolve().parents[2]
    control_manifest = json.loads((root / "contracts/fixtures/release-control.json").read_text())
    treatment_manifest = json.loads(
        (root / "contracts/fixtures/release-treatment.json").read_text()
    )
    control = client.post(
        f"/api/v1/agents/{agent['id']}/releases",
        headers={**operator_headers, "Idempotency-Key": "release-control-job"},
        json=control_manifest,
    ).json()
    treatment = client.post(
        f"/api/v1/agents/{agent['id']}/releases",
        headers={**operator_headers, "Idempotency-Key": "release-treatment-job"},
        json=treatment_manifest,
    ).json()
    environment = client.post(
        f"/api/v1/agents/{agent['id']}/environments",
        headers={**operator_headers, "Idempotency-Key": "environment-staging-job"},
        json={
            "name": "staging",
            "flag_name": "support_release",
            "stable_release_id": control["id"],
        },
    ).json()
    task = {
        "external_id": "case-001",
        "category": "refund_window",
        "input": {
            "task_input": {"message": "Can I return this order?"},
            "tool_fixtures": {"orders": {}, "policies": {}},
            "required_tools": [],
        },
        "expected": {"decision": "ineligible"},
    }
    source_task = {
        "id": task["external_id"],
        "category": task["category"],
        "input": task["input"]["task_input"],
        "tool_fixtures": task["input"]["tool_fixtures"],
        "required_tools": task["input"]["required_tools"],
        "expected": task["expected"],
    }
    dataset = client.post(
        "/api/v1/datasets",
        headers={**operator_headers, "Idempotency-Key": "dataset-job"},
        json={
            "name": "job-holdout",
            "schema_version": 1,
            "source": "generated",
            "checksum": canonical_hash([source_task]),
            "task_count": 1,
            "generator_metadata": {"version": "fixture-v1", "seed": 42},
            "tasks": [task],
        },
    ).json()
    experiment = client.post(
        "/api/v1/experiments",
        headers={**operator_headers, "Idempotency-Key": "experiment-job"},
        json={
            "agent_id": agent["id"],
            "environment_id": environment["id"],
            "control_release_id": control["id"],
            "treatment_release_id": treatment["id"],
            "dataset_id": dataset["id"],
            "hypothesis": "The treatment improves task success.",
            "expected_direction": "increase",
            "planned_sample_size": 1,
            "primary_metric": "support_task_success",
            "guardrails": {},
        },
    )
    assert experiment.status_code == 201, experiment.json()
    return agent, environment, control, treatment, dataset, experiment.json()


def test_dataset_import_checksum_and_idempotency(client, operator_headers):
    task = {
        "external_id": "case-001",
        "category": "refund_window",
        "input": {"message": "Can I return this order?"},
        "expected": {"decision": "ineligible"},
    }
    checksum = canonical_hash(
        [
            {
                "id": "case-001",
                "category": "refund_window",
                "input": task["input"],
                "expected": task["expected"],
            }
        ]
    )
    payload = {
        "name": "dataset-replay",
        "schema_version": 1,
        "source": "generated",
        "checksum": checksum,
        "task_count": 1,
        "generator_metadata": {"version": "fixture-v1", "seed": 42},
        "tasks": [task],
    }
    headers = {**operator_headers, "Idempotency-Key": "dataset-replay"}
    created = client.post("/api/v1/datasets", headers=headers, json=payload)
    replay = client.post("/api/v1/datasets", headers=headers, json=payload)
    assert created.status_code == replay.status_code == 201
    assert created.json()["id"] == replay.json()["id"]
    conflict = client.post(
        "/api/v1/datasets",
        headers=headers,
        json={**payload, "name": "dataset-different"},
    )
    assert conflict.status_code == 409


def test_job_requires_live_opt_in_and_persists_worker_run_once(client, operator_headers):
    agent, environment, control, treatment, dataset, experiment = _create_experiment(
        client, operator_headers
    )
    job_request = {
        "confirm_live": True,
        "mode": "offline",
        "limit": 1,
        "concurrency": 1,
        "max_total_tokens": 100,
        "max_provider_calls": 10,
        "max_cost_usd": None,
        "seed": 42,
    }
    disabled = client.post(
        f"/api/v1/experiments/{experiment['id']}/jobs",
        headers={**operator_headers, "Idempotency-Key": "job-disabled"},
        json=job_request,
    )
    assert disabled.status_code == 503
    assert disabled.json()["error"]["code"] == "benchmark_execution_disabled"

    token_response = client.post(
        f"/api/v1/agents/{agent['id']}/environments/{environment['id']}/runtime-tokens",
        headers={**operator_headers, "Idempotency-Key": "worker-token"},
        json={"name": "worker staging"},
    )
    assert token_response.status_code == 201
    worker_token = token_response.json()["token"]
    client.app.state.settings = replace(
        client.app.state.settings,
        benchmark_enabled=True,
        gemini_api_key="test-key",
        gemini_model="configured-model",
        benchmark_runtime_token=worker_token,
    )
    created = client.post(
        f"/api/v1/experiments/{experiment['id']}/jobs",
        headers={**operator_headers, "Idempotency-Key": "job-accepted"},
        json=job_request,
    )
    assert created.status_code == 201, created.json()
    job_id = UUID(created.json()["id"])
    with client.app.state.session_factory.begin() as session:
        job = session.get(Job, job_id)
        assert job is not None
        snapshot = job.input_snapshot
        assert snapshot["control"]["release_id"] == control["id"]
        assert snapshot["dataset"]["tasks"][0]["id"] == "case-001"
        assert snapshot["dataset"]["tasks"][0]["task_id"]
        assert snapshot["dataset"]["tasks"][0]["input"] == {"message": "Can I return this order?"}
        assert snapshot["dataset"]["tasks"][0]["tool_fixtures"] == {
            "orders": {},
            "policies": {},
        }
        stored_token = session.scalar(
            select(RuntimeToken).where(RuntimeToken.token_hash == hash_runtime_secret(worker_token))
        )
        assert stored_token is not None
        task = session.scalar(
            select(DatasetTask).where(DatasetTask.dataset_id == UUID(dataset["id"]))
        )
        assert task is not None
        release = session.scalar(select(Release).where(Release.id == UUID(control["id"])))
        assert release is not None

    factory = client.app.state.session_factory
    assert claim_next_job(factory, "test-worker") == job_id
    run_payload = {
        "client_run_id": "offline-control-case-001",
        "job_id": str(job_id),
        "experiment_id": experiment["id"],
        "task_id": str(task.id),
        "agent_id": agent["id"],
        "environment_id": environment["id"],
        "identity_hash": "a" * 64,
        "release_id": control["id"],
        "release_hash": release.sha256,
        "mode": "offline",
        "assignment": {
            "source": "offline",
            "arm": "control",
            "pair_id": "case-001",
            "release_id": UUID(control["id"]),
        },
        "status": "completed",
        "success": True,
        "tokens_in": 10,
        "tokens_out": 5,
        "provider_calls": 1,
        "provider_http_requests": 2,
        "preflight_input_tokens_estimate": 9,
        "cost": None,
        "latency_ms": 12,
        "error_code": None,
        "evaluation": {"success": True, "field_matches": {"decision": True}},
        "trace_events": [],
    }
    run_id = persist_worker_run(factory, run_payload)
    with factory() as session:
        assert session.get(Run, run_id).assignment["release_id"] == control["id"]
    run_payload["assignment"]["release_id"] = control["id"]
    assert persist_worker_run(factory, run_payload) == run_id
    status = client.get(f"/api/v1/jobs/{job_id}", headers=operator_headers)
    assert status.json()["progress"] == {"completed": 1, "attempted": 1, "total": 2}
