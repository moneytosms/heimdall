import json
from collections import deque
from typing import Any
from uuid import UUID

import pytest
from app.integrations.flagsmith import (
    EnvironmentBinding,
    UnsupportedOperation,
)
from app.integrations.flagsmith_native import FlagsmithNative

CONTROL = "11111111-1111-4111-8111-111111111111"
TREATMENT = "22222222-2222-4222-8222-222222222222"
IDENTITY_RELEASE = "33333333-3333-4333-8333-333333333333"


class Resolver:
    def resolve(self, reference: str) -> str:
        return {
            "management-token": "fake-management-token",
            "staging-environment-key": "fake-environment-key",
        }[reference]


class FakeTransport:
    def __init__(self, responses: list[tuple[int, Any]]) -> None:
        self.responses = deque(responses)
        self.requests: list[tuple[str, str, dict[str, str], Any]] = []

    def request(
        self,
        method: str,
        url: str,
        headers: dict[str, str],
        body: bytes | None,
        timeout: float,
    ) -> tuple[int, bytes]:
        self.requests.append((method, url, dict(headers), body))
        status, response = self.responses.popleft()
        if isinstance(response, bytes):
            return status, response
        return status, json.dumps(response).encode()


def binding(name: str = "staging") -> EnvironmentBinding:
    return EnvironmentBinding(
        id=UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"),
        agent_slug="support-agent",
        name=name,
        flagsmith_project_id="9",
        environment_key_ref="staging-environment-key",
        flag_name="support_release",
        stable_release_id=UUID(CONTROL),
    )


def native(responses: list[tuple[int, Any]]) -> tuple[FlagsmithNative, FakeTransport]:
    transport = FakeTransport(responses)
    adapter = FlagsmithNative(
        "http://flagsmith.test/api/v1/",
        "management-token",
        Resolver(),
        transport=transport,
    )
    return adapter, transport


def feature_response() -> dict[str, Any]:
    return {
        "id": 17,
        "name": "support_release",
        "type": "MULTIVARIATE",
        "multivariate_options": [
            {
                "id": 21,
                "key": "treatment-v1",
                "type": "string",
                "string_value": TREATMENT,
            }
        ],
    }


def feature_list() -> dict[str, Any]:
    return {"count": 1, "next": None, "results": [feature_response()]}


def feature_states() -> list[dict[str, Any]]:
    return [
        {
            "id": 22,
            "feature_state_value": CONTROL,
            "enabled": True,
            "identity": None,
            "feature_segment": None,
            "multivariate_feature_state_values": [
                {
                    "multivariate_feature_option": {"id": 21},
                    "percentage_allocation": 0,
                }
            ],
        }
    ]


def metrics() -> list[dict[str, Any]]:
    return [
        {
            "id": 31,
            "name": "support_success",
            "aggregation": "occurrence",
            "direction": "up",
            "definition": {"version": 1, "event": "support_success"},
        }
    ]


def empty_experiments() -> dict[str, Any]:
    return {"count": 0, "next": None, "results": []}


def native_body() -> dict[str, Any]:
    return {
        "feature": 17,
        "name": "heimdall-bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
        "hypothesis": "Treatment improves successful support resolutions.",
        "metrics": [{"metric": 31, "expected_direction": "increase"}],
        "experiment_rollout": {
            "enabled": True,
            "rollout_percentage": 100,
            "feature_state_value": {"type": "string", "value": CONTROL},
            "multivariate_feature_state_values": [
                {"multivariate_feature_option": 21, "percentage_allocation": 50}
            ],
        },
    }


def native_plan() -> dict[str, Any]:
    return {
        "body": native_body(),
        "binding": {
            "control_release_id": CONTROL,
            "treatment_release_id": TREATMENT,
            "treatment_key": "treatment-v1",
            "primary_metric": "support_success",
            "expected_direction": "increase",
        },
    }


def experiment_detail(status: str) -> dict[str, Any]:
    return {
        "id": 41,
        "feature": {"id": 17, "name": "support_release"},
        "name": native_body()["name"],
        "hypothesis": native_body()["hypothesis"],
        "status": status,
        "metrics": [
            {
                "metric": {"id": 31, "name": "support_success"},
                "expected_direction": "increase",
            }
        ],
        "experiment_rollout": native_body()["experiment_rollout"],
    }


def test_get_state_normalizes_release_allocations_and_revision() -> None:
    adapter, transport = native(
        [
            (200, feature_list()),
            (200, feature_states()),
            (200, empty_experiments()),
        ]
    )

    result = adapter.get_state(binding())

    assert result["flag_name"] == "support_release"
    assert result["allocations"] == {CONTROL: 100, TREATMENT: 0}
    assert result["active_experiment_id"] is None
    assert result["experiment_status"] is None
    assert result["stable_release_id"] == CONTROL
    assert len(result["revision"]) == 64
    assert all(
        request[2]["Authorization"] == "Api-Key fake-management-token"
        for request in transport.requests
    )
    assert "fake-environment-key" not in json.dumps(result)


def test_get_state_reports_active_experiment_and_treatment_mapping() -> None:
    adapter, _ = native(
        [
            (200, feature_list()),
            (200, feature_states()),
            (
                200,
                {
                    "count": 1,
                    "next": None,
                    "results": [
                        {
                            "id": 41,
                            "name": native_body()["name"],
                            "status": "running",
                            "feature": {"id": 17, "name": "support_release"},
                        }
                    ],
                },
            ),
            (200, experiment_detail("running")),
        ]
    )

    result = adapter.get_state(binding())

    assert result["active_experiment_id"] == 41
    assert result["experiment_status"] == "running"
    assert result["variations"] == [{"key": "treatment-v1", "release_id": TREATMENT}]


def test_identity_evaluation_uses_transient_sdk_get_without_management_token() -> None:
    adapter, transport = native([(200, {"feature_state_value": IDENTITY_RELEASE})])

    result = adapter.evaluate_identities(binding(), ["safe-test-identity"])

    assert result == {"safe-test-identity": IDENTITY_RELEASE}
    method, url, headers, body = transport.requests[0]
    assert method == "GET"
    assert "transient=true" in url
    assert "feature=support_release" in url
    assert headers == {
        "Accept": "application/json",
        "X-Environment-Key": "fake-environment-key",
    }
    assert body is None
    assert "/events/" not in url


def test_prepare_experiment_returns_exact_native_body_from_verified_prerequisites() -> (
    None
):
    adapter, _ = native(
        [
            (200, feature_list()),
            (200, feature_states()),
            (200, metrics()),
        ]
    )
    snapshot = {
        "experiment_id": "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
        "name": "heimdall-bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
        "hypothesis": "Treatment improves successful support resolutions.",
        "primary_metric": "support_success",
        "expected_direction": "increase",
        "control_release_id": CONTROL,
        "treatment_release_id": TREATMENT,
        "treatment_key": "treatment-v1",
    }

    assert adapter.prepare_experiment(binding(), snapshot) == native_plan()


def test_create_experiment_posts_approved_body_and_confirms_readback() -> None:
    detail = experiment_detail("created")
    adapter, transport = native(
        [
            (200, feature_list()),
            (200, feature_states()),
            (200, metrics()),
            (200, empty_experiments()),
            (200, empty_experiments()),
            (201, {"id": 41, "status": "created"}),
            (200, detail),
        ]
    )

    result = adapter.create_experiment(binding(), native_plan())

    assert result == {
        "flagsmith_experiment_id": 41,
        "status": "created",
        "flagsmith_metric_id": 31,
        "metric_key": "support_success",
        "variations": [{"key": "treatment-v1", "release_id": TREATMENT}],
        "verified": True,
        "reconciliation_required": False,
    }
    post = next(request for request in transport.requests if request[0] == "POST")
    assert post[3] is not None
    assert json.loads(post[3]) == native_body()


def test_pause_reads_back_paused_and_keeps_rollout_override_label() -> None:
    adapter, transport = native(
        [
            (200, experiment_detail("running")),
            (200, feature_list()),
            (200, {"status": "ok"}),
            (200, experiment_detail("paused")),
        ]
    )

    result = adapter.pause_experiment(binding(), 41)

    assert result == {
        "flagsmith_experiment_id": 41,
        "status": "paused",
        "label": "Paused (keeps rollout override)",
        "rollout_override_retained": True,
    }
    pause_request = next(
        request for request in transport.requests if request[0] == "POST"
    )
    assert pause_request[1].endswith("/experiments/41/pause/")


def test_start_requires_created_state_and_confirms_running_readback() -> None:
    adapter, transport = native(
        [
            (200, experiment_detail("created")),
            (200, feature_list()),
            (200, {}),
            (200, experiment_detail("running")),
        ]
    )

    result = adapter.start_experiment(binding(), 41)

    assert result["status"] == "running"
    start_request = next(
        request for request in transport.requests if request[0] == "POST"
    )
    assert start_request[1].endswith("/experiments/41/start/")


def test_results_are_read_only_and_bound_to_the_flag() -> None:
    adapter, transport = native(
        [
            (200, experiment_detail("paused")),
            (200, feature_list()),
            (200, {"results": None}),
        ]
    )

    result = adapter.get_results(binding(), 41)

    assert result == {"flagsmith_experiment_id": 41, "results": None}
    assert all(request[0] == "GET" for request in transport.requests)


def test_mutations_fail_closed_outside_staging_and_without_transport_calls() -> None:
    adapter, transport = native([])

    with pytest.raises(UnsupportedOperation):
        adapter.start_experiment(binding("production"), 41)
    with pytest.raises(UnsupportedOperation):
        adapter.complete_experiment(binding(), 41, "control")

    assert transport.requests == []
