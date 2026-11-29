from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

import app.services.operations as operations_service
from app.api.operations import router as operations_router
from app.models import AuditEvent, Dataset, Experiment, Operation


class FakeFlagsmith:
    def __init__(self) -> None:
        self.control_id = ""
        self.candidate_id = ""
        self.state: dict[str, Any] = {}
        self.writes: list[str] = []
        self.fail_after_rollout = False
        self.mismatch_readback = False
        self.experiment_id = 0
        self.read_calls = 0
        self.before_write = None
        self.create_plan = None

    def get_state(self, _binding):
        self.read_calls += 1
        return copy.deepcopy(self.state)

    def set_allocation(self, _binding, release_id, percentage):
        self.writes.append("rollout")
        if self.before_write is not None:
            self.before_write()
        candidate = str(release_id)
        self.state["allocations"] = {
            self.control_id: 100 - percentage,
            candidate: percentage,
        }
        self.state["revision"] = "after-rollout"
        if self.mismatch_readback:
            self.state["allocations"][candidate] = max(0, percentage - 1)
        if self.fail_after_rollout:
            raise RuntimeError("write outcome is ambiguous")

    def restore_snapshot(self, _binding, snapshot):
        self.writes.append("rollback")
        self.state = copy.deepcopy(snapshot)

    def prepare_experiment(self, _binding, experiment):
        return {
            "body": {
                "experiment_rollout": {
                    "enabled": False,
                    "rollout_percentage": 100,
                    "multivariate_feature_state_values": [
                        {"multivariate_feature_option": 7, "percentage_allocation": 50}
                    ],
                }
            },
            "binding": {
                "control_release_id": experiment["control_release_id"],
                "treatment_release_id": experiment["treatment_release_id"],
                "treatment_key": experiment["treatment_key"],
                "primary_metric": experiment["primary_metric"],
                "expected_direction": experiment["expected_direction"],
            },
        }

    def create_experiment(self, _binding, plan):
        self.writes.append("create_experiment")
        self.create_plan = copy.deepcopy(plan)
        self.experiment_id = 42
        self.state.update(
            {
                "active_experiment_id": self.experiment_id,
                "experiment_status": "created",
                "experiment_rollout_enabled": False,
                "variations": [{"key": "candidate", "release_id": self.candidate_id}],
            }
        )
        return {
            "flagsmith_experiment_id": self.experiment_id,
            "status": "created",
            "flagsmith_metric_id": 7,
            "metric_key": "support_task_success",
            "variations": [{"key": "candidate", "release_id": self.candidate_id}],
            "rollout_enabled": False,
            "verified": True,
            "reconciliation_required": False,
        }

    def verify_created_experiment(self, _binding, _plan, experiment_id):
        self.read_calls += 1
        return {
            "flagsmith_experiment_id": experiment_id,
            "status": self.state.get("experiment_status"),
            "flagsmith_metric_id": 7,
            "metric_key": "support_task_success",
            "variations": [{"key": "candidate", "release_id": self.candidate_id}],
            "rollout_enabled": self.state.get("experiment_rollout_enabled"),
            "verified": True,
            "reconciliation_required": False,
        }

    def start_experiment(self, _binding, experiment_id):
        self.writes.append("start_experiment")
        self.state["experiment_status"] = "running"
        self.state["experiment_rollout_enabled"] = True
        return {
            "flagsmith_experiment_id": experiment_id,
            "status": "running",
            "rollout_enabled": True,
        }

    def pause_experiment(self, _binding, experiment_id):
        self.writes.append("pause_experiment")
        self.state["experiment_status"] = "paused"
        return {
            "flagsmith_experiment_id": experiment_id,
            "status": "paused",
            "rollout_enabled": True,
            "rollout_override_retained": True,
        }


def _attach_routes(client: TestClient) -> None:
    if not any(
        getattr(route, "path", None) == "/api/v1/operations/{operation_id}"
        for route in client.app.routes
    ):
        client.app.include_router(operations_router, prefix="/api/v1")


def _create_environment(client, headers, name="staging"):
    repo = Path(__file__).resolve().parents[2]
    agent_response = client.post(
        "/api/v1/agents",
        headers={**headers, "Idempotency-Key": f"{name}-agent"},
        json={"slug": "support-agent", "name": "Support agent", "supported_capabilities": []},
    )
    assert agent_response.status_code == 201, agent_response.json()
    agent = agent_response.json()

    release_ids = []
    for fixture_name, idem in [
        ("release-control.json", "control"),
        ("release-treatment.json", "treatment"),
    ]:
        manifest = json.loads((repo / "contracts/fixtures" / fixture_name).read_text())
        response = client.post(
            f"/api/v1/agents/{agent['id']}/releases",
            headers={**headers, "Idempotency-Key": f"{name}-{idem}"},
            json=manifest,
        )
        assert response.status_code == 201, response.json()
        release_ids.append(response.json()["id"])

    environment_response = client.post(
        f"/api/v1/agents/{agent['id']}/environments",
        headers={**headers, "Idempotency-Key": f"{name}-environment"},
        json={
            "name": name,
            "flagsmith_project_id": "1",
            "environment_key_ref": "TEST_FLAGSMITH_ENV_KEY",
            "flag_name": "support_release",
            "stable_release_id": release_ids[0],
        },
    )
    assert environment_response.status_code == 201, environment_response.json()
    return agent, release_ids, environment_response.json()


def _fake_for(environment, release_ids):
    fake = FakeFlagsmith()
    fake.control_id, fake.candidate_id = release_ids
    fake.state = {
        "flag_name": "support_release",
        "allocations": {release_ids[0]: 100, release_ids[1]: 0},
        "active_experiment_id": None,
        "experiment_status": None,
        "experiment_rollout_enabled": None,
        "variations": [],
        "stable_release_id": release_ids[0],
        "revision": "initial",
    }
    return fake


def _propose_rollout(client, headers, environment, treatment_id, key="proposal-1"):
    return client.post(
        f"/api/v1/environments/{environment['id']}/operations",
        headers={**headers, "Idempotency-Key": key},
        json={
            "kind": "rollout",
            "candidate_release_id": treatment_id,
            "percentage": 10,
            "reason": "Approved staging canary",
        },
    )


@pytest.fixture
def governance_client(client, operator_headers):
    _attach_routes(client)
    return client


def test_rollout_requires_exact_operator_approval_and_replay_is_safe(
    governance_client, operator_headers
):
    client = governance_client
    _, releases, environment = _create_environment(client, operator_headers)
    fake = _fake_for(environment, releases)
    client.app.state.flagsmith = fake

    proposed = _propose_rollout(client, operator_headers, environment, releases[1])
    assert proposed.status_code == 201, proposed.json()
    proposal = proposed.json()
    assert proposal["state"] == "proposed"
    assert fake.writes == []

    replay_proposal = _propose_rollout(
        client, operator_headers, environment, releases[1], key="proposal-1"
    )
    assert replay_proposal.status_code == 201
    assert replay_proposal.json()["operation_id"] == proposal["operation_id"]
    conflict = client.post(
        f"/api/v1/environments/{environment['id']}/operations",
        headers={**operator_headers, "Idempotency-Key": "proposal-1"},
        json={
            "kind": "rollout",
            "candidate_release_id": releases[1],
            "percentage": 11,
            "reason": "Changed proposal",
        },
    )
    assert conflict.status_code == 409

    wrong_hash = client.post(
        f"/api/v1/operations/{proposal['operation_id']}/approve",
        headers={**operator_headers, "Idempotency-Key": "approval-1"},
        json={"proposal_hash": "0" * 64, "confirm": True},
    )
    assert wrong_hash.status_code == 409
    assert fake.writes == []

    approval_headers = {**operator_headers, "Idempotency-Key": "approval-1"}
    body = {"proposal_hash": proposal["proposal_hash"], "confirm": True}
    approved = client.post(
        f"/api/v1/operations/{proposal['operation_id']}/approve",
        headers=approval_headers,
        json=body,
    )
    assert approved.status_code == 200, approved.json()
    assert approved.json()["state"] == "verified"
    assert fake.writes == ["rollout"]

    replay = client.post(
        f"/api/v1/operations/{proposal['operation_id']}/approve",
        headers=approval_headers,
        json=body,
    )
    assert replay.status_code == 200, replay.json()
    assert replay.json()["state"] == "verified"
    assert fake.writes == ["rollout"]

    with client.app.state.session_factory() as session:
        audit = session.query(AuditEvent).filter_by(operation_id=UUID(proposal["operation_id"]))
        assert {row.action for row in audit} >= {
            "operation_proposed",
            "operation_approved",
            "operation_verified",
        }


def test_stale_snapshot_expires_approval_without_writing(governance_client, operator_headers):
    client = governance_client
    _, releases, environment = _create_environment(client, operator_headers)
    fake = _fake_for(environment, releases)
    client.app.state.flagsmith = fake

    proposal = _propose_rollout(client, operator_headers, environment, releases[1]).json()
    fake.state["allocations"] = {releases[0]: 80, releases[1]: 20}
    fake.state["revision"] = "external-drift"
    response = client.post(
        f"/api/v1/operations/{proposal['operation_id']}/approve",
        headers={**operator_headers, "Idempotency-Key": "approval-stale"},
        json={"proposal_hash": proposal["proposal_hash"], "confirm": True},
    )
    assert response.status_code == 409
    detail = client.get(f"/api/v1/operations/{proposal['operation_id']}", headers=operator_headers)
    assert detail.json()["state"] == "expired"
    assert fake.writes == []


def test_policy_revision_change_expires_existing_proposal(governance_client, operator_headers):
    client = governance_client
    _, releases, environment = _create_environment(client, operator_headers)
    fake = _fake_for(environment, releases)
    client.app.state.flagsmith = fake
    proposal = _propose_rollout(client, operator_headers, environment, releases[1]).json()

    policy = client.get(
        f"/api/v1/environments/{environment['id']}/policy", headers=operator_headers
    ).json()
    rules = dict(policy["rules"])
    rules["max_initial_rollout_percent"] = 5
    updated = client.put(
        f"/api/v1/environments/{environment['id']}/policy",
        headers={**operator_headers, "Idempotency-Key": "policy-stale"},
        json={"rules": rules},
    )
    assert updated.status_code == 200, updated.json()

    response = client.post(
        f"/api/v1/operations/{proposal['operation_id']}/approve",
        headers={**operator_headers, "Idempotency-Key": "approve-policy-stale"},
        json={"proposal_hash": proposal["proposal_hash"], "confirm": True},
    )
    assert response.status_code == 409
    detail = client.get(f"/api/v1/operations/{proposal['operation_id']}", headers=operator_headers)
    assert detail.json()["state"] == "expired"
    assert fake.writes == []


@pytest.mark.parametrize("failure_mode", ["partial", "readback"])
def test_uncertain_or_mismatched_readback_needs_reconciliation(
    governance_client, operator_headers, failure_mode
):
    client = governance_client
    _, releases, environment = _create_environment(client, operator_headers)
    fake = _fake_for(environment, releases)
    fake.fail_after_rollout = failure_mode == "partial"
    fake.mismatch_readback = failure_mode == "readback"
    client.app.state.flagsmith = fake

    proposal = _propose_rollout(client, operator_headers, environment, releases[1]).json()
    response = client.post(
        f"/api/v1/operations/{proposal['operation_id']}/approve",
        headers={**operator_headers, "Idempotency-Key": f"approval-{failure_mode}"},
        json={"proposal_hash": proposal["proposal_hash"], "confirm": True},
    )
    assert response.status_code == 200, response.json()
    assert response.json()["state"] == "needs_reconciliation"
    assert fake.writes == ["rollout"]
    assert response.json()["execution"]["verified"] is False


def test_verified_operation_snapshot_is_restored_only_by_new_approved_rollback(
    governance_client, operator_headers
):
    client = governance_client
    _, releases, environment = _create_environment(client, operator_headers)
    fake = _fake_for(environment, releases)
    client.app.state.flagsmith = fake

    rollout = _propose_rollout(client, operator_headers, environment, releases[1]).json()
    approved_rollout = client.post(
        f"/api/v1/operations/{rollout['operation_id']}/approve",
        headers={**operator_headers, "Idempotency-Key": "approved-rollout"},
        json={"proposal_hash": rollout["proposal_hash"], "confirm": True},
    ).json()
    assert approved_rollout["state"] == "verified"
    assert fake.state["allocations"][releases[1]] == 10

    rollback = client.post(
        f"/api/v1/environments/{environment['id']}/operations",
        headers={**operator_headers, "Idempotency-Key": "rollback-proposal"},
        json={
            "kind": "rollback",
            "snapshot_operation_id": rollout["operation_id"],
            "reason": "Restore the prior verified snapshot",
        },
    )
    assert rollback.status_code == 201, rollback.json()
    assert rollback.json()["state"] == "proposed"
    assert fake.state["allocations"][releases[1]] == 10

    restored = client.post(
        f"/api/v1/operations/{rollback.json()['operation_id']}/approve",
        headers={**operator_headers, "Idempotency-Key": "rollback-approval"},
        json={"proposal_hash": rollback.json()["proposal_hash"], "confirm": True},
    )
    assert restored.status_code == 200, restored.json()
    assert restored.json()["state"] == "verified"
    assert fake.writes == ["rollout", "rollback"]
    assert fake.state["allocations"] == {releases[0]: 100, releases[1]: 0}


def test_native_experiment_lifecycle_uses_approved_verified_operations(
    governance_client, operator_headers, monkeypatch
):
    client = governance_client
    agent, releases, environment = _create_environment(client, operator_headers)
    if not hasattr(Experiment, "expected_direction"):
        monkeypatch.setattr(Experiment, "expected_direction", "increase", raising=False)
    with client.app.state.session_factory.begin() as session:
        dataset = Dataset(
            name="native-operation-dataset",
            schema_version=1,
            checksum="d" * 64,
            task_count=1,
            source="test",
        )
        session.add(dataset)
        session.flush()
        experiment = Experiment(
            agent_id=UUID(agent["id"]),
            environment_id=UUID(environment["id"]),
            control_release_id=UUID(releases[0]),
            treatment_release_id=UUID(releases[1]),
            dataset_id=dataset.id,
            hypothesis="Treatment improves measured task success",
            status="draft",
            planned_sample_size=1,
            primary_metric="support_task_success",
            guardrails={},
        )
        if hasattr(experiment, "expected_direction"):
            experiment.expected_direction = "increase"
        session.add(experiment)
        session.flush()
        experiment_id = str(experiment.id)

    fake = _fake_for(environment, releases)
    client.app.state.flagsmith = fake
    create_proposal = client.post(
        f"/api/v1/environments/{environment['id']}/operations",
        headers={**operator_headers, "Idempotency-Key": "experiment-create-proposal"},
        json={
            "kind": "create_experiment",
            "experiment_id": experiment_id,
            "treatment_key": "candidate",
            "reason": "Prepare the predeclared native experiment",
        },
    )
    assert create_proposal.status_code == 201, create_proposal.json()
    assert create_proposal.json()["state"] == "proposed"
    create_approved = client.post(
        f"/api/v1/operations/{create_proposal.json()['operation_id']}/approve",
        headers={**operator_headers, "Idempotency-Key": "experiment-create-approval"},
        json={"proposal_hash": create_proposal.json()["proposal_hash"], "confirm": True},
    )
    assert create_approved.status_code == 200, create_approved.json()
    assert create_approved.json()["state"] == "verified"
    assert fake.create_plan["body"]["experiment_rollout"]["enabled"] is False
    assert fake.state["experiment_rollout_enabled"] is False

    start_proposal = client.post(
        f"/api/v1/environments/{environment['id']}/operations",
        headers={**operator_headers, "Idempotency-Key": "experiment-start-proposal"},
        json={
            "kind": "start_experiment",
            "experiment_id": experiment_id,
            "reason": "Start the verified staging experiment",
        },
    )
    assert start_proposal.status_code == 201, start_proposal.json()
    assert start_proposal.json()["state"] == "proposed"
    started = client.post(
        f"/api/v1/operations/{start_proposal.json()['operation_id']}/approve",
        headers={**operator_headers, "Idempotency-Key": "experiment-start-approval"},
        json={"proposal_hash": start_proposal.json()["proposal_hash"], "confirm": True},
    )
    assert started.status_code == 200, started.json()
    assert started.json()["state"] == "verified"
    assert fake.state["experiment_rollout_enabled"] is True

    pause_proposal = client.post(
        f"/api/v1/environments/{environment['id']}/operations",
        headers={**operator_headers, "Idempotency-Key": "experiment-pause-proposal"},
        json={
            "kind": "pause_experiment",
            "experiment_id": experiment_id,
            "reason": "Pause while preserving native allocation",
        },
    )
    assert pause_proposal.status_code == 201, pause_proposal.json()
    assert pause_proposal.json()["state"] == "proposed"
    paused = client.post(
        f"/api/v1/operations/{pause_proposal.json()['operation_id']}/approve",
        headers={**operator_headers, "Idempotency-Key": "experiment-pause-approval"},
        json={"proposal_hash": pause_proposal.json()["proposal_hash"], "confirm": True},
    )
    assert paused.status_code == 200, paused.json()
    assert paused.json()["state"] == "verified"
    assert fake.writes == ["create_experiment", "start_experiment", "pause_experiment"]
    assert fake.state["experiment_status"] == "paused"


def test_policy_write_is_revisioned_and_idempotent(governance_client, operator_headers):
    client = governance_client
    _, _, environment = _create_environment(client, operator_headers)
    initial = client.get(
        f"/api/v1/environments/{environment['id']}/policy", headers=operator_headers
    )
    assert initial.status_code == 200
    rules = dict(initial.json()["rules"])
    rules["max_initial_rollout_percent"] = 5
    headers = {**operator_headers, "Idempotency-Key": "policy-update-1"}
    body = {"rules": rules}

    updated = client.put(
        f"/api/v1/environments/{environment['id']}/policy", headers=headers, json=body
    )
    assert updated.status_code == 200, updated.json()
    assert updated.json()["revision"] == initial.json()["revision"] + 1
    replay = client.put(
        f"/api/v1/environments/{environment['id']}/policy", headers=headers, json=body
    )
    assert replay.status_code == 200
    assert replay.json() == updated.json()

    mismatch = client.put(
        f"/api/v1/environments/{environment['id']}/policy",
        headers=headers,
        json={"rules": {**rules, "max_initial_rollout_percent": 6}},
    )
    assert mismatch.status_code == 409


def test_policy_update_is_rejected_while_durable_execution_is_in_progress(
    governance_client, operator_headers
):
    client = governance_client
    _, releases, environment = _create_environment(client, operator_headers)
    fake = _fake_for(environment, releases)
    client.app.state.flagsmith = fake
    proposal = _propose_rollout(client, operator_headers, environment, releases[1]).json()
    policy_url = f"/api/v1/environments/{environment['id']}/policy"
    update_result = {}

    def try_update_policy():
        policy = client.get(policy_url, headers=operator_headers).json()
        rules = dict(policy["rules"])
        rules["max_initial_rollout_percent"] = 5
        update_result["response"] = client.put(
            policy_url,
            headers={**operator_headers, "Idempotency-Key": "policy-during-execution"},
            json={"rules": rules},
        )

    fake.before_write = try_update_policy
    approved = client.post(
        f"/api/v1/operations/{proposal['operation_id']}/approve",
        headers={**operator_headers, "Idempotency-Key": "policy-race-approval"},
        json={"proposal_hash": proposal["proposal_hash"], "confirm": True},
    )

    assert approved.status_code == 200, approved.json()
    assert approved.json()["state"] == "verified"
    assert update_result["response"].status_code == 409
    assert update_result["response"].json()["error"]["code"] == "operation_in_progress"


def test_orphan_execution_readback_is_idempotent_and_never_replays_mutation(
    governance_client, operator_headers
):
    client = governance_client
    _, releases, environment = _create_environment(client, operator_headers)
    fake = _fake_for(environment, releases)
    client.app.state.flagsmith = fake
    proposal = _propose_rollout(client, operator_headers, environment, releases[1]).json()
    with client.app.state.session_factory.begin() as session:
        operation = session.get(Operation, UUID(proposal["operation_id"]))
        operation.state = "executing"  # Simulate a process lost after durable intent.
        operation.approved_by = "operator"

    before_reads = fake.read_calls
    headers = {**operator_headers, "Idempotency-Key": "orphan-reconcile-1"}
    body = {"confirm": True}
    reconciled = client.post(
        f"/api/v1/operations/{proposal['operation_id']}/reconcile",
        headers=headers,
        json=body,
    )
    assert reconciled.status_code == 200, reconciled.json()
    assert reconciled.json()["state"] == "needs_reconciliation"
    evidence = reconciled.json()["execution"]["orphan_reconciliation"]
    assert evidence["fresh_readback"] == fake.state
    assert evidence["mutation_replayed"] is False
    assert fake.read_calls == before_reads + 1
    assert fake.writes == []

    replay = client.post(
        f"/api/v1/operations/{proposal['operation_id']}/reconcile",
        headers=headers,
        json=body,
    )
    assert replay.status_code == 200
    assert replay.json() == reconciled.json()
    assert fake.read_calls == before_reads + 1
    assert fake.writes == []

    blocked = client.post(
        f"/api/v1/environments/{environment['id']}/operations",
        headers={**operator_headers, "Idempotency-Key": "blocked-after-orphan"},
        json={
            "kind": "rollout",
            "candidate_release_id": releases[1],
            "percentage": 10,
            "reason": "Must wait for a separately approved rollback",
        },
    )
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "operation_reconciliation_required"


def test_reconciliation_winning_intent_gap_causes_executor_to_skip(
    governance_client, operator_headers, monkeypatch
):
    client = governance_client
    _, releases, environment = _create_environment(client, operator_headers)
    fake = _fake_for(environment, releases)
    client.app.state.flagsmith = fake
    proposal = _propose_rollout(client, operator_headers, environment, releases[1]).json()
    original_lock = operations_service._lock_execution_scope
    reconciliation_won = False

    def reconcile_before_executor_lock(session, operation_id, environment_id):
        nonlocal reconciliation_won
        if not reconciliation_won:
            reconciliation_won = True
            with client.app.state.session_factory.begin() as reconciliation_session:
                operations_service.reconcile_orphan_execution(
                    reconciliation_session,
                    operation_id,
                    True,
                    "gap-reconciliation",
                    "operator",
                    fake,
                )
        return original_lock(session, operation_id, environment_id)

    monkeypatch.setattr(operations_service, "_lock_execution_scope", reconcile_before_executor_lock)
    response = client.post(
        f"/api/v1/operations/{proposal['operation_id']}/approve",
        headers={**operator_headers, "Idempotency-Key": "gap-approval"},
        json={"proposal_hash": proposal["proposal_hash"], "confirm": True},
    )

    assert response.status_code == 200, response.json()
    assert response.json()["state"] == "needs_reconciliation"
    assert reconciliation_won is True
    assert fake.writes == []


def test_partial_rollout_requires_separate_approved_snapshot_rollback(
    governance_client, operator_headers
):
    client = governance_client
    _, releases, environment = _create_environment(client, operator_headers)
    fake = _fake_for(environment, releases)
    client.app.state.flagsmith = fake
    policy_url = f"/api/v1/environments/{environment['id']}/policy"
    policy = client.get(policy_url, headers=operator_headers).json()
    rules = dict(policy["rules"])
    rules["require_evaluation_for_promotion"] = False
    policy_update = client.put(
        policy_url,
        headers={**operator_headers, "Idempotency-Key": "allow-staging-exploration"},
        json={"rules": rules},
    )
    assert policy_update.status_code == 200, policy_update.json()

    first_proposal = _propose_rollout(
        client, operator_headers, environment, releases[1], key="first-rollout-proposal"
    ).json()
    first = client.post(
        f"/api/v1/operations/{first_proposal['operation_id']}/approve",
        headers={**operator_headers, "Idempotency-Key": "first-rollout-approval"},
        json={"proposal_hash": first_proposal["proposal_hash"], "confirm": True},
    ).json()
    assert first["state"] == "verified"

    fake.fail_after_rollout = True
    partial_proposal = client.post(
        f"/api/v1/environments/{environment['id']}/operations",
        headers={**operator_headers, "Idempotency-Key": "partial-rollout-proposal"},
        json={
            "kind": "rollout",
            "candidate_release_id": releases[1],
            "percentage": 20,
            "reason": "Increase staging allocation after inspection",
        },
    ).json()
    partial = client.post(
        f"/api/v1/operations/{partial_proposal['operation_id']}/approve",
        headers={**operator_headers, "Idempotency-Key": "partial-rollout-approval"},
        json={"proposal_hash": partial_proposal["proposal_hash"], "confirm": True},
    ).json()
    assert partial["state"] == "needs_reconciliation"
    fake.fail_after_rollout = False

    blocked = client.post(
        f"/api/v1/environments/{environment['id']}/operations",
        headers={**operator_headers, "Idempotency-Key": "blocked-rollout-after-partial"},
        json={
            "kind": "rollout",
            "candidate_release_id": releases[1],
            "percentage": 15,
            "reason": "Cannot proceed while prior execution is uncertain",
        },
    )
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "operation_reconciliation_required"

    rollback = client.post(
        f"/api/v1/environments/{environment['id']}/operations",
        headers={**operator_headers, "Idempotency-Key": "separate-rollback-proposal"},
        json={
            "kind": "rollback",
            "snapshot_operation_id": first_proposal["operation_id"],
            "reason": "Restore the last verified snapshot",
        },
    )
    assert rollback.status_code == 201, rollback.json()
    assert rollback.json()["state"] == "proposed"
    restored = client.post(
        f"/api/v1/operations/{rollback.json()['operation_id']}/approve",
        headers={**operator_headers, "Idempotency-Key": "separate-rollback-approval"},
        json={"proposal_hash": rollback.json()["proposal_hash"], "confirm": True},
    )
    assert restored.status_code == 200, restored.json()
    assert restored.json()["state"] == "verified"
    assert fake.writes == ["rollout", "rollout", "rollback"]

    partial_detail = client.get(
        f"/api/v1/operations/{partial_proposal['operation_id']}", headers=operator_headers
    ).json()
    assert partial_detail["state"] == "failed"
    assert partial_detail["execution"]["reconciled_by"] == rollback.json()["operation_id"]


@pytest.mark.parametrize("readback_matches", [True, False])
def test_unverified_native_create_reconciles_by_readback_without_replay(
    governance_client, operator_headers, monkeypatch, readback_matches
):
    client = governance_client
    agent, releases, environment = _create_environment(client, operator_headers)
    if not hasattr(Experiment, "expected_direction"):
        monkeypatch.setattr(Experiment, "expected_direction", "increase", raising=False)
    with client.app.state.session_factory.begin() as session:
        dataset = Dataset(
            name="native-reconcile-dataset",
            schema_version=1,
            checksum="e" * 64,
            task_count=1,
            source="test",
        )
        session.add(dataset)
        session.flush()
        experiment = Experiment(
            agent_id=UUID(agent["id"]),
            environment_id=UUID(environment["id"]),
            control_release_id=UUID(releases[0]),
            treatment_release_id=UUID(releases[1]),
            dataset_id=dataset.id,
            hypothesis="Treatment improves measured task success",
            status="draft",
            planned_sample_size=1,
            primary_metric="support_task_success",
            guardrails={},
        )
        if hasattr(experiment, "expected_direction"):
            experiment.expected_direction = "increase"
        session.add(experiment)
        session.flush()
        experiment_id = str(experiment.id)

    fake = _fake_for(environment, releases)
    original_create = fake.create_experiment

    def unverified_create(binding, plan):
        result = original_create(binding, plan)
        return {**result, "verified": False, "reconciliation_required": True}

    fake.create_experiment = unverified_create
    if not readback_matches:
        original_verify = fake.verify_created_experiment
        fake.verify_created_experiment = lambda b, p, i: {
            **original_verify(b, p, i),
            "status": "running",
        }
    client.app.state.flagsmith = fake
    proposal = client.post(
        f"/api/v1/environments/{environment['id']}/operations",
        headers={**operator_headers, "Idempotency-Key": "reconcile-create-proposal"},
        json={
            "kind": "create_experiment",
            "experiment_id": experiment_id,
            "treatment_key": "candidate",
            "reason": "Prepare the predeclared native experiment",
        },
    ).json()
    created = client.post(
        f"/api/v1/operations/{proposal['operation_id']}/approve",
        headers={**operator_headers, "Idempotency-Key": "reconcile-create-approval"},
        json={"proposal_hash": proposal["proposal_hash"], "confirm": True},
    ).json()
    assert created["state"] == "needs_reconciliation"

    reconciled = client.post(
        f"/api/v1/operations/{proposal['operation_id']}/reconcile",
        headers={**operator_headers, "Idempotency-Key": "reconcile-create"},
        json={"confirm": True},
    )
    assert reconciled.status_code == 200, reconciled.json()
    body = reconciled.json()
    assert fake.writes == ["create_experiment"]
    assert body["execution"]["create_reconciliation"]["mutation_replayed"] is False
    start = client.post(
        f"/api/v1/environments/{environment['id']}/operations",
        headers={**operator_headers, "Idempotency-Key": "reconcile-start-proposal"},
        json={
            "kind": "start_experiment",
            "experiment_id": experiment_id,
            "reason": "Start the reconciled staging experiment",
        },
    )
    if readback_matches:
        assert body["state"] == "verified"
        assert start.status_code == 201, start.json()
        assert start.json()["state"] == "proposed"
    else:
        assert body["state"] == "needs_reconciliation"
        assert body["execution"]["create_reconciliation"]["verified"] is False
        assert start.status_code == 409 or start.json()["state"] == "blocked"
