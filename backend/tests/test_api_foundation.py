import json
from pathlib import Path
from uuid import UUID, uuid4

from app.models import Dataset, Experiment
from app.schemas import ReleaseManifest
from app.services.common import canonical_hash


def test_health_live_and_ready(client):
    assert client.get("/health/live").status_code == 200
    assert client.get("/health/ready").json()["migration"] == "0001_initial"


def test_operator_routes_require_bearer(client):
    response = client.get("/api/v1/agents")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthorized"


def test_release_digest_matches_shared_vector():
    repo = Path(__file__).resolve().parents[2]
    manifest = json.loads((repo / "contracts/fixtures/release-control.json").read_text())
    normalized = ReleaseManifest.model_validate(manifest).model_dump(mode="json")
    assert (
        canonical_hash(normalized)
        == "2c62857ea6e8657e1037feaa7f858d1ff1c99f3ae22b53373e2f9d9046939b99"
    )


def test_release_is_immutable_and_diffable(client, operator_headers):
    agent = client.post(
        "/api/v1/agents",
        headers={**operator_headers, "Idempotency-Key": "agent-support"},
        json={
            "slug": "support-agent",
            "name": "Support agent",
            "supported_capabilities": ["tool_calling"],
        },
    )
    assert agent.status_code == 201
    assert agent.json()["supported_capabilities"] == ["tool_calling"]
    agent_id = agent.json()["id"]
    fixture = Path(__file__).resolve().parents[2] / "contracts/fixtures/release-control.json"
    manifest = json.loads(fixture.read_text())
    first = client.post(
        f"/api/v1/agents/{agent_id}/releases",
        headers={**operator_headers, "Idempotency-Key": "release-control"},
        json=manifest,
    )
    assert first.status_code == 201
    replay = client.post(
        f"/api/v1/agents/{agent_id}/releases",
        headers={**operator_headers, "Idempotency-Key": "release-control"},
        json=manifest,
    )
    assert replay.status_code == 201
    assert replay.json()["id"] == first.json()["id"]
    mismatch = client.post(
        f"/api/v1/agents/{agent_id}/releases",
        headers={**operator_headers, "Idempotency-Key": "release-control"},
        json={**manifest, "system_prompt": "changed"},
    )
    assert mismatch.status_code == 409
    fetched = client.get(f"/api/v1/releases/{first.json()['id']}", headers=operator_headers)
    assert fetched.json()["sha256"] == first.json()["sha256"]


def test_runtime_token_scope_resolve_and_run_idempotency(client, operator_headers):
    agent = client.post(
        "/api/v1/agents",
        headers={**operator_headers, "Idempotency-Key": "agent-support"},
        json={
            "slug": "support-agent",
            "name": "Support agent",
            "supported_capabilities": ["tool_calling"],
        },
    ).json()
    fixture = Path(__file__).resolve().parents[2] / "contracts/fixtures/release-control.json"
    manifest = json.loads(fixture.read_text())
    release = client.post(
        f"/api/v1/agents/{agent['id']}/releases",
        headers={**operator_headers, "Idempotency-Key": "release-control"},
        json=manifest,
    ).json()
    treatment_manifest = json.loads(
        (
            Path(__file__).resolve().parents[2] / "contracts/fixtures/release-treatment.json"
        ).read_text()
    )
    treatment = client.post(
        f"/api/v1/agents/{agent['id']}/releases",
        headers={**operator_headers, "Idempotency-Key": "release-treatment"},
        json=treatment_manifest,
    ).json()
    environment_response = client.post(
        f"/api/v1/agents/{agent['id']}/environments",
        headers={**operator_headers, "Idempotency-Key": "environment-staging"},
        json={
            "name": "staging",
            "flag_name": "support_release",
            "stable_release_id": release["id"],
        },
    )
    assert environment_response.status_code == 201, environment_response.json()
    environment = environment_response.json()
    issued = client.post(
        f"/api/v1/agents/{agent['id']}/environments/{environment['id']}/runtime-tokens",
        headers={**operator_headers, "Idempotency-Key": "runtime-token-1"},
        json={"name": "sdk staging"},
    )
    assert issued.status_code == 201
    runtime_headers = {"Authorization": f"Bearer {issued.json()['token']}"}
    descriptor = client.post(
        "/api/v1/runtime/resolve",
        headers=runtime_headers,
        json={"agent_slug": "support-agent", "environment": "staging"},
    )
    assert descriptor.status_code == 200
    assert descriptor.json()["stable_release_id"] == release["id"]
    with client.app.state.session_factory.begin() as session:
        dataset = Dataset(
            name="runtime-test",
            schema_version=1,
            checksum="b" * 64,
            task_count=1,
            source="test",
            generator_metadata={},
        )
        session.add(dataset)
        session.flush()
        session.add(
            Experiment(
                agent_id=UUID(agent["id"]),
                environment_id=UUID(environment["id"]),
                control_release_id=UUID(release["id"]),
                treatment_release_id=UUID(treatment["id"]),
                dataset_id=dataset.id,
                hypothesis="skill improves support success",
                status="running",
                planned_sample_size=1,
                primary_metric="support_task_success",
                guardrails={},
                flagsmith_experiment_id=42,
                flagsmith_metric_id=7,
                flagsmith_metric_key="support_task_success",
                flagsmith_variations=[{"key": "candidate", "release_id": treatment["id"]}],
            )
        )
    native_state = {
        "active_experiment_id": 42,
        "experiment_status": "running",
        "stable_release_id": release["id"],
        "variations": [{"key": "candidate", "release_id": treatment["id"]}],
    }

    class ReadOnlyFlagsmith:
        def get_state(self, binding):
            assert binding.name == "staging"
            return native_state

    client.app.state.flagsmith = ReadOnlyFlagsmith()
    active_descriptor = client.post(
        "/api/v1/runtime/resolve",
        headers=runtime_headers,
        json={"agent_slug": "support-agent", "environment": "staging"},
    )
    assert active_descriptor.status_code == 200
    assert active_descriptor.json()["experiment"]["variations"] == [
        {"key": "control", "release_id": release["id"]},
        {"key": "candidate", "release_id": treatment["id"]},
    ]
    control_assignment = client.post(
        "/api/v1/runtime/resolve",
        headers=runtime_headers,
        json={
            "agent_slug": "support-agent",
            "environment": "staging",
            "evaluated_release_id": release["id"],
            "assignment_source": "experiment",
            "variant_key": "control",
            "flagsmith_experiment_id": 42,
        },
    )
    assert control_assignment.status_code == 200
    assert control_assignment.json()["assignment"]["release_id"] == release["id"]
    assert control_assignment.json()["assignment"]["experiment_id"]
    treatment_assignment = client.post(
        "/api/v1/runtime/resolve",
        headers=runtime_headers,
        json={
            "agent_slug": "support-agent",
            "environment": "staging",
            "evaluated_release_id": treatment["id"],
            "assignment_source": "experiment",
            "variant_key": "candidate",
            "flagsmith_experiment_id": 42,
        },
    )
    assert treatment_assignment.status_code == 200
    assert treatment_assignment.json()["assignment"]["release_id"] == treatment["id"]
    native_state["experiment_status"] = "paused"
    paused_descriptor = client.post(
        "/api/v1/runtime/resolve",
        headers=runtime_headers,
        json={"agent_slug": "support-agent", "environment": "staging"},
    )
    assert paused_descriptor.status_code == 200
    assert paused_descriptor.json()["experiment"] is None
    run_id = str(uuid4())
    payload = {
        "client_run_id": run_id,
        "agent_slug": "support-agent",
        "environment": "staging",
        "identity_hash": "a" * 64,
        "release_id": release["id"],
        "release_hash": release["sha256"],
        "mode": "offline",
        "assignment": {"source": "offline", "release_id": release["id"]},
        "status": "completed",
        "success": True,
        "input_tokens": 10,
        "output_tokens": 5,
        "latency_ms": 50,
        "trace_events": [
            {"sequence": 1, "type": "evaluation_completed", "payload": {"success": True}}
        ],
    }
    first = client.post(
        "/api/v1/runtime/runs",
        headers={**runtime_headers, "Idempotency-Key": run_id},
        json=payload,
    )
    assert first.status_code == 201
    replay = client.post(
        "/api/v1/runtime/runs",
        headers={**runtime_headers, "Idempotency-Key": run_id},
        json=payload,
    )
    assert replay.status_code == 200
    assert replay.json()["id"] == first.json()["id"]
    mismatch = client.post(
        "/api/v1/runtime/runs",
        headers={**runtime_headers, "Idempotency-Key": run_id},
        json={**payload, "success": False},
    )
    assert mismatch.status_code == 409
    raw_identity = {**payload, "identity": "user-123"}
    rejected = client.post(
        "/api/v1/runtime/runs",
        headers={**runtime_headers, "Idempotency-Key": run_id},
        json=raw_identity,
    )
    assert rejected.status_code == 422
    assert rejected.json()["error"]["code"] == "validation_error"
