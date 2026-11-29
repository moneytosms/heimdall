from __future__ import annotations

import json
from pathlib import Path
from uuid import UUID

from app.models import Dataset, Environment, Experiment, Job, Release, Run
from app.services.policies import default_policy_rules, release_checks, rollout_checks


def _seed(client, headers, environment_name="production"):
    repo = Path(__file__).resolve().parents[2]
    agent_response = client.post(
        "/api/v1/agents",
        headers={**headers, "Idempotency-Key": f"{environment_name}-agent"},
        json={"slug": "support-agent", "name": "Policy agent"},
    )
    assert agent_response.status_code == 201, agent_response.json()
    agent = agent_response.json()
    releases = []
    for filename, key in [
        ("release-control.json", "control"),
        ("release-treatment.json", "candidate"),
    ]:
        manifest = json.loads((repo / "contracts/fixtures" / filename).read_text())
        response = client.post(
            f"/api/v1/agents/{agent['id']}/releases",
            headers={**headers, "Idempotency-Key": f"{environment_name}-{key}"},
            json=manifest,
        )
        assert response.status_code == 201, response.json()
        releases.append(response.json())
    env_response = client.post(
        f"/api/v1/agents/{agent['id']}/environments",
        headers={**headers, "Idempotency-Key": f"{environment_name}-environment"},
        json={
            "name": environment_name,
            "flag_name": "support_release",
            "stable_release_id": releases[0]["id"],
        },
    )
    assert env_response.status_code == 201, env_response.json()
    return agent, releases, env_response.json()


def _snapshot(control_id, candidate_id):
    return {
        "allocations": {control_id: 90, candidate_id: 10},
        "active_experiment_id": None,
        "experiment_status": None,
        "variations": [],
    }


def _add_experiment_and_runtime_rows(session, agent, environment, releases):
    dataset = Dataset(
        name=f"policy-evidence-{environment['id']}",
        schema_version=1,
        checksum="a" * 64,
        task_count=2,
        source="test",
    )
    session.add(dataset)
    session.flush()
    experiment = Experiment(
        agent_id=UUID(agent["id"]),
        environment_id=UUID(environment["id"]),
        control_release_id=UUID(releases[0]["id"]),
        treatment_release_id=UUID(releases[1]["id"]),
        dataset_id=dataset.id,
        hypothesis="The treatment improves success",
        status="paused",
        planned_sample_size=2,
        primary_metric="support_task_success",
        guardrails={},
        flagsmith_experiment_id=42,
        flagsmith_metric_id=7,
        flagsmith_metric_key="support_task_success",
        flagsmith_variations=[{"key": "candidate", "release_id": releases[1]["id"]}],
    )
    session.add(experiment)
    session.flush()
    for index, release in enumerate(releases):
        session.add(
            Run(
                client_run_id=f"runtime-{index}",
                request_hash="b" * 64,
                agent_id=UUID(agent["id"]),
                environment_id=UUID(environment["id"]),
                experiment_id=experiment.id,
                identity_hash=(str(index + 1) * 64),
                release_id=UUID(release["id"]),
                release_hash=release["sha256"],
                mode="online",
                assignment={"source": "experiment"},
                status="completed",
                success=True,
            )
        )
    session.flush()
    return experiment


def _add_completed_worker_job(
    session,
    agent,
    environment,
    releases,
    experiment,
    *,
    control_success=False,
    candidate_success=True,
):
    job = Job(
        experiment_id=experiment.id,
        mode="offline",
        status="completed",
        parameters={"limit": 2},
        progress={"completed": 4, "total": 4},
    )
    session.add(job)
    session.flush()
    for release_index, release in enumerate(releases):
        for sample_index in range(2):
            session.add(
                Run(
                    client_run_id=f"worker-{release_index}-{sample_index}",
                    request_hash="c" * 64,
                    agent_id=UUID(agent["id"]),
                    environment_id=UUID(environment["id"]),
                    experiment_id=experiment.id,
                    job_id=job.id,
                    identity_hash=(str(release_index + 3) * 64),
                    release_id=UUID(release["id"]),
                    release_hash=release["sha256"],
                    mode="offline",
                    assignment={"source": "offline"},
                    status="completed",
                    success=candidate_success if release_index == 1 else control_success,
                )
            )
    session.flush()
    return job


def test_runtime_self_attested_rows_do_not_satisfy_promotion_evidence(client, operator_headers):
    agent, releases, environment = _seed(client, operator_headers)
    with client.app.state.session_factory.begin() as session:
        _add_experiment_and_runtime_rows(session, agent, environment, releases)
        rules = {
            **default_policy_rules(),
            "min_evaluated_runs_per_arm": 2,
            "min_candidate_success_rate": 0.5,
        }
        checks = rollout_checks(
            session,
            session.get(Environment, UUID(environment["id"])),
            rules,
            _snapshot(releases[0]["id"], releases[1]["id"]),
            UUID(releases[1]["id"]),
            50,
        )

    by_rule = {item["rule"]: item for item in checks}
    assert by_rule["promotion_evidence"]["passed"] is False
    assert by_rule["min_evaluated_runs_per_arm"]["passed"] is False


def test_completed_worker_rows_satisfy_evidence_and_quality_threshold(client, operator_headers):
    agent, releases, environment = _seed(client, operator_headers)
    with client.app.state.session_factory.begin() as session:
        experiment = _add_experiment_and_runtime_rows(session, agent, environment, releases)
        _add_completed_worker_job(session, agent, environment, releases, experiment)
        rules = {
            **default_policy_rules(),
            "min_evaluated_runs_per_arm": 2,
            "min_candidate_success_rate": 0.85,
            "max_success_drop_pp": 3,
        }
        env = session.get(Environment, UUID(environment["id"]))
        checks = rollout_checks(
            session,
            env,
            rules,
            _snapshot(releases[0]["id"], releases[1]["id"]),
            UUID(releases[1]["id"]),
            50,
        )

    by_rule = {item["rule"]: item for item in checks}
    assert by_rule["promotion_evidence"]["passed"] is True
    assert by_rule["min_evaluated_runs_per_arm"]["passed"] is True
    assert by_rule["min_candidate_success_rate"]["passed"] is True
    assert "worker" in by_rule["promotion_evidence"]["message"]


def test_completed_worker_rows_fail_candidate_floor_and_drop_threshold(client, operator_headers):
    agent, releases, environment = _seed(client, operator_headers)
    with client.app.state.session_factory.begin() as session:
        experiment = _add_experiment_and_runtime_rows(session, agent, environment, releases)
        _add_completed_worker_job(
            session,
            agent,
            environment,
            releases,
            experiment,
            control_success=True,
            candidate_success=False,
        )
        rules = {
            **default_policy_rules(),
            "min_evaluated_runs_per_arm": 2,
            "min_candidate_success_rate": 0.85,
            "max_success_drop_pp": 3,
        }
        env = session.get(Environment, UUID(environment["id"]))
        checks = rollout_checks(
            session,
            env,
            rules,
            _snapshot(releases[0]["id"], releases[1]["id"]),
            UUID(releases[1]["id"]),
            50,
        )

    by_rule = {item["rule"]: item for item in checks}
    assert by_rule["promotion_evidence"]["passed"] is True
    assert by_rule["min_candidate_success_rate"]["passed"] is False
    assert by_rule["max_success_drop_pp"]["passed"] is False


def test_release_policy_checks_allowed_tools_and_token_bounds(client, operator_headers):
    agent, releases, environment = _seed(client, operator_headers)
    with client.app.state.session_factory.begin() as session:
        release = session.get(Release, UUID(releases[1]["id"]))
        release.manifest = {
            **release.manifest,
            "tools": ["shell"],
            "harness": {**release.manifest["harness"], "max_total_tokens": 5000},
        }
        session.flush()
        env = session.get(Environment, UUID(environment["id"]))
        _, checks = release_checks(session, env, default_policy_rules(), release.id)

    by_rule = {item["rule"]: item for item in checks}
    assert by_rule["allowed_tools"]["passed"] is False
    assert by_rule["max_total_tokens_per_run"]["passed"] is False
