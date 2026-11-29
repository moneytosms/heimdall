import json
from collections import deque
from typing import Any
from uuid import UUID

import pytest

from app.config import Settings
from app.integrations.flagsmith import (
    EnvironmentBinding,
    FlagsmithUnavailable,
    UnsupportedOperation,
)
from app.integrations.flagsmith_native import FlagsmithNative
from app.main import _flagsmith_for_settings

CONTROL = "11111111-1111-4111-8111-111111111111"
TREATMENT = "22222222-2222-4222-8222-222222222222"
IDENTITY_RELEASE = "33333333-3333-4333-8333-333333333333"


class Resolver:
    def resolve(self, reference: str) -> str:
        return {
            "management-token": "fake-management-token",
            "staging-environment-key": "fake-environment-key",
            "production-environment-key": "fake-production-environment-key",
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
        environment_key_ref=f"{name}-environment-key",
        flag_name="support_release",
        stable_release_id=UUID(CONTROL),
    )


def native(
    responses: list[tuple[int, Any]], management_auth_scheme: str = "Api-Key"
) -> tuple[FlagsmithNative, FakeTransport]:
    transport = FakeTransport(responses)
    adapter = FlagsmithNative(
        "http://flagsmith.test/api/v1/",
        "management-token",
        Resolver(),
        transport=transport,
        management_auth_scheme=management_auth_scheme,
    )
    return adapter, transport


def feature_response() -> dict[str, Any]:
    return {
        "id": 17,
        "name": "support_release",
        "type": "MULTIVARIATE",
        "num_segment_overrides": 0,
        "num_identity_overrides": 0,
        "multivariate_options": [
            {
                "id": 21,
                "key": "treatment-v1",
                "type": "unicode",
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
            "name": "support_task_success",
            "aggregation": "occurrence",
            "direction": "up",
            "definition": {"version": 1, "event": "support_task_success"},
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
            "enabled": False,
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
            "primary_metric": "support_task_success",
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
                "metric": {"id": 31, "name": "support_task_success"},
                "expected_direction": "increase",
            }
        ],
        "experiment_rollout": {
            **native_body()["experiment_rollout"],
            "enabled": status in {"running", "paused"},
        },
    }


def production_scope(
    weight: int = 10, second_weight: int | None = None
) -> list[tuple[int, Any]]:
    feature = feature_response()
    variants = [{"id": 21, "weight": weight}]
    if second_weight is not None:
        feature["multivariate_options"].append(
            {
                "id": 22,
                "key": "treatment-v2",
                "type": "string",
                "string_value": IDENTITY_RELEASE,
            }
        )
        variants.append({"id": 22, "weight": second_weight})
    return [
        (
            200,
            {
                "id": 8,
                "name": "production",
                "project": 9,
                "minimum_change_request_approvals": None,
            },
        ),
        (200, {"count": 1, "next": None, "results": [feature]}),
        (
            200,
            {
                "environment_default": {
                    "enabled": True,
                    "value": {"type": "string", "value": CONTROL},
                    "variants": variants,
                },
                "segment_overrides": [],
            },
        ),
        (200, empty_experiments()),
    ]


def allocation_snapshot() -> dict[str, Any]:
    return {
        "flag_name": "support_release",
        "allocations": {CONTROL: 75, TREATMENT: 10, IDENTITY_RELEASE: 15},
        "stable_release_id": CONTROL,
        "active_experiment_id": None,
        "experiment_status": None,
        "revision": "a" * 64,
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
    assert result["experiment_rollout_enabled"] is None
    assert result["stable_release_id"] == CONTROL
    assert len(result["revision"]) == 64
    assert all(
        request[2]["Authorization"] == "Api-Key fake-management-token"
        for request in transport.requests
    )
    assert "fake-environment-key" not in json.dumps(result)


def test_management_auth_scheme_token_is_used_only_for_management_requests() -> None:
    adapter, transport = native(
        [
            (200, feature_list()),
            (200, feature_states()),
            (200, empty_experiments()),
        ],
        management_auth_scheme="Token",
    )

    adapter.get_state(binding())

    assert all(
        request[2]["Authorization"] == "Token fake-management-token"
        for request in transport.requests
    )


def test_management_auth_scheme_rejects_unapproved_values() -> None:
    with pytest.raises(ValueError, match="Unsupported Flagsmith management auth scheme"):
        native([], management_auth_scheme="Bearer")

    with pytest.raises(ValueError, match="Unsupported Flagsmith management auth scheme"):
        Settings(
            database_url="sqlite://",
            operator_token=None,
            flagsmith_api_url="http://flagsmith.test/api/v1/",
            flagsmith_management_token_ref=None,
            allowed_model_profiles=frozenset(),
            allowed_tools=frozenset(),
            flagsmith_management_auth_scheme="Bearer",
        )


def test_settings_reads_management_auth_scheme(monkeypatch) -> None:
    monkeypatch.setenv("HEIMDALL_FLAGSMITH_MANAGEMENT_AUTH_SCHEME", "Token")

    assert Settings.from_env().flagsmith_management_auth_scheme == "Token"


def test_main_passes_management_auth_scheme_to_adapter() -> None:
    settings = Settings(
        database_url="sqlite://",
        operator_token=None,
        flagsmith_api_url="http://flagsmith.test/api/v1/",
        flagsmith_management_token_ref="test-management-ref",
        allowed_model_profiles=frozenset(),
        allowed_tools=frozenset(),
        flagsmith_management_auth_scheme="Token",
    )

    adapter = _flagsmith_for_settings(settings)

    assert isinstance(adapter, FlagsmithNative)
    assert adapter.management_auth_scheme == "Token"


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
    assert result["experiment_rollout_enabled"] is True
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
        "primary_metric": "support_task_success",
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
        "metric_key": "support_task_success",
        "variations": [{"key": "treatment-v1", "release_id": TREATMENT}],
        "rollout_enabled": False,
        "verified": True,
        "reconciliation_required": False,
    }
    post = next(request for request in transport.requests if request[0] == "POST")
    assert post[3] is not None
    assert json.loads(post[3]) == native_body()


@pytest.mark.parametrize(
    ("metric_entry", "verified"),
    [
        (31, True),
        ({"id": 31, "name": "support_task_success"}, True),
        (99, False),
        (True, False),
        ("31", False),
    ],
)
def test_create_readback_accepts_integer_or_object_metric(
    metric_entry: Any, verified: bool
) -> None:
    detail = experiment_detail("created")
    detail["metrics"] = [{"metric": metric_entry, "expected_direction": "increase"}]
    adapter, _ = native(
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

    assert result["verified"] is verified
    assert result["reconciliation_required"] is not verified


def test_create_rejects_enabled_plan_before_mutation() -> None:
    adapter, transport = native([(200, feature_list())])
    plan = native_plan()
    plan["body"]["experiment_rollout"]["enabled"] = True

    with pytest.raises(UnsupportedOperation):
        adapter.create_experiment(binding(), plan)

    assert all(request[0] != "POST" for request in transport.requests)


def test_create_with_enabled_readback_requires_reconciliation() -> None:
    detail = experiment_detail("created")
    detail["experiment_rollout"]["enabled"] = True
    adapter, _ = native(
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

    assert result["status"] == "created"
    assert result["rollout_enabled"] is True
    assert result["verified"] is False
    assert result["reconciliation_required"] is True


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
        "rollout_enabled": True,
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
    assert result["rollout_enabled"] is True
    start_request = next(
        request for request in transport.requests if request[0] == "POST"
    )
    assert start_request[1].endswith("/experiments/41/start/")


def test_start_refuses_created_experiment_with_enabled_rollout() -> None:
    detail = experiment_detail("created")
    detail["experiment_rollout"]["enabled"] = True
    adapter, transport = native([(200, detail), (200, feature_list())])

    with pytest.raises(FlagsmithUnavailable):
        adapter.start_experiment(binding(), 41)

    assert all(request[0] != "POST" for request in transport.requests)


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


def test_set_allocation_patches_full_variant_state_and_reads_back() -> None:
    responses = production_scope(10, 15)
    responses += [(200, {})]
    responses += production_scope(20, 15)
    adapter, transport = native(responses)

    adapter.set_allocation(binding("production"), UUID(TREATMENT), 20)

    patch = next(request for request in transport.requests if request[0] == "PATCH")
    assert (
        "/api/__future__/environments/fake-production-environment-key/features/17/"
        in patch[1]
    )
    assert json.loads(patch[3]) == {
        "environment_default": {
            "variants": [
                {"id": 21, "weight": 20},
                {"id": 22, "weight": 15},
            ]
        }
    }
    assert sum(request[0] == "GET" for request in transport.requests) == 8


def test_restore_snapshot_restores_only_managed_variant_weights() -> None:
    responses = production_scope(20, 15)
    responses += [(200, {})]
    responses += production_scope(10, 15)
    adapter, transport = native(responses)

    adapter.restore_snapshot(binding("production"), allocation_snapshot())

    patch = next(request for request in transport.requests if request[0] == "PATCH")
    assert json.loads(patch[3]) == {
        "environment_default": {
            "variants": [
                {"id": 21, "weight": 10},
                {"id": 22, "weight": 15},
            ]
        }
    }


@pytest.mark.parametrize(
    "feature_override",
    [
        {"num_identity_overrides": 1},
        {"num_identity_overrides": None},
        {"num_segment_overrides": 1},
    ],
)
def test_allocation_blocks_when_overrides_exist(
    feature_override: dict[str, Any],
) -> None:
    responses = production_scope(10)
    responses[1] = (
        200,
        {
            "count": 1,
            "next": None,
            "results": [{**feature_response(), **feature_override}],
        },
    )
    adapter, transport = native(responses)

    with pytest.raises(UnsupportedOperation):
        adapter.set_allocation(binding("production"), UUID(TREATMENT), 20)

    assert all(request[0] != "PATCH" for request in transport.requests)


def _scope_with_uncounted_identity_overrides(
    weight: int, dynamo: Any
) -> list[tuple[int, Any]]:
    responses = production_scope(weight)
    responses[1] = (
        200,
        {
            "count": 1,
            "next": None,
            "results": [{**feature_response(), "num_identity_overrides": None}],
        },
    )
    responses.insert(2, (200, {"id": 9, "enable_dynamo_db": dynamo}))
    return responses


def test_allocation_treats_uncounted_core_identity_overrides_as_zero() -> None:
    responses = _scope_with_uncounted_identity_overrides(0, False)
    responses += [(200, {})]
    responses += _scope_with_uncounted_identity_overrides(10, False)
    adapter, transport = native(responses)

    adapter.set_allocation(binding("production"), UUID(TREATMENT), 10)

    assert any(request[1].endswith("/projects/9/") for request in transport.requests)
    assert sum(request[0] == "PATCH" for request in transport.requests) == 1


@pytest.mark.parametrize("dynamo", [True, None])
def test_allocation_blocks_uncounted_identity_overrides_outside_core(
    dynamo: Any,
) -> None:
    adapter, transport = native(_scope_with_uncounted_identity_overrides(0, dynamo))

    with pytest.raises(UnsupportedOperation):
        adapter.set_allocation(binding("production"), UUID(TREATMENT), 10)

    assert all(request[0] != "PATCH" for request in transport.requests)


@pytest.mark.parametrize(
    "audience",
    [None, {"match": "any", "segment_ids": []}, {"match": "any", "segments": []}],
)
def test_create_readback_accepts_untargeted_audience_shapes(audience: Any) -> None:
    detail = experiment_detail("created")
    detail["experiment_rollout"]["audience"] = audience
    adapter, _ = native(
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

    assert adapter.create_experiment(binding(), native_plan())["verified"] is True


def test_create_readback_rejects_targeted_audience() -> None:
    detail = experiment_detail("created")
    detail["experiment_rollout"]["audience"] = {"match": "any", "segments": [5]}
    adapter, _ = native(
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

    assert adapter.create_experiment(binding(), native_plan())["verified"] is False


def test_allocation_blocks_workflows_and_active_experiments_before_patch() -> None:
    workflow_responses = production_scope(10)
    workflow_responses[0] = (
        200,
        {
            "id": 8,
            "name": "production",
            "project": 9,
            "minimum_change_request_approvals": 1,
        },
    )
    adapter, transport = native(workflow_responses)
    with pytest.raises(UnsupportedOperation):
        adapter.set_allocation(binding("production"), UUID(TREATMENT), 20)
    assert len(transport.requests) == 1
    assert transport.requests[0][0] == "GET"

    active_responses = production_scope(10)
    active_responses[-1] = (
        200,
        {
            "count": 1,
            "next": None,
            "results": [
                {
                    "id": 41,
                    "name": "live-experiment",
                    "status": "running",
                    "feature": {"id": 17, "name": "support_release"},
                }
            ],
        },
    )
    adapter, transport = native(active_responses)
    with pytest.raises(UnsupportedOperation):
        adapter.set_allocation(binding("production"), UUID(TREATMENT), 20)
    assert all(request[0] != "PATCH" for request in transport.requests)
