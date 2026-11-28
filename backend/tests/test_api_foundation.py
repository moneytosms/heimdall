import json
from pathlib import Path
from uuid import uuid4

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
        headers=operator_headers,
        json={"slug": "support-agent", "name": "Support agent"},
    )
    assert agent.status_code == 201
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
        headers=operator_headers,
        json={"slug": "support-agent", "name": "Support agent"},
    ).json()
    fixture = Path(__file__).resolve().parents[2] / "contracts/fixtures/release-control.json"
    manifest = json.loads(fixture.read_text())
    release = client.post(
        f"/api/v1/agents/{agent['id']}/releases",
        headers={**operator_headers, "Idempotency-Key": "release-control"},
        json=manifest,
    ).json()
    environment_response = client.post(
        f"/api/v1/agents/{agent['id']}/environments",
        headers=operator_headers,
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
