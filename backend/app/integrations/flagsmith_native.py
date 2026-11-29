"""Native Flagsmith adapter for the pinned v2.295.2 management API.

The management routes and payloads follow Flagsmith commit
5369ece3ff3aefbd021d2496f82a7ce0e9cd04d6. Runtime identity evaluation uses
the transient SDK endpoint and does not emit experimentation events.
"""

from __future__ import annotations

import hashlib
import json
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Mapping
from typing import Any, Protocol
from uuid import UUID

from app.integrations.flagsmith import (
    EnvironmentBinding,
    FlagsmithUnavailable,
    ManagementSecretResolver,
    UnsupportedOperation,
)


class HttpTransport(Protocol):
    def request(
        self,
        method: str,
        url: str,
        headers: Mapping[str, str],
        body: bytes | None,
        timeout: float,
    ) -> tuple[int, bytes]: ...


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(
        self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str
    ) -> None:
        return None


class UrllibTransport:
    def request(
        self,
        method: str,
        url: str,
        headers: Mapping[str, str],
        body: bytes | None,
        timeout: float,
    ) -> tuple[int, bytes]:
        request = urllib.request.Request(
            url,
            data=body,
            headers=dict(headers),
            method=method,
        )
        opener = urllib.request.build_opener(_NoRedirect)
        try:
            with opener.open(request, timeout=timeout) as response:
                return response.status, response.read()
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read()


class FlagsmithNative:
    """Read and operate on the verified Flagsmith API surface.

    Production allocation uses the pinned experimental update-flag route and
    requires a clean scope plus independent readback. Approval remains upstream.
    """

    def __init__(
        self,
        api_url: str,
        management_token_ref: str,
        secret_resolver: ManagementSecretResolver,
        transport: HttpTransport | None = None,
        timeout: float = 10.0,
        management_auth_scheme: str = "Api-Key",
    ) -> None:
        parsed = urllib.parse.urlsplit(api_url)
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.netloc
            or parsed.username is not None
            or parsed.password is not None
            or parsed.query
            or parsed.fragment
            or not parsed.path.rstrip("/").endswith("/api/v1")
        ):
            raise ValueError("Flagsmith API URL must end in /api/v1")
        if not management_token_ref:
            raise ValueError("Flagsmith management token reference is required")
        if management_auth_scheme not in {"Api-Key", "Token"}:
            raise ValueError("Unsupported Flagsmith management auth scheme")
        self.api_url = api_url.rstrip("/") + "/"
        self.management_token_ref = management_token_ref
        self.management_auth_scheme = management_auth_scheme
        self.secret_resolver = secret_resolver
        self.transport = transport or UrllibTransport()
        self.timeout = timeout

    def get_state(self, binding: EnvironmentBinding) -> dict[str, Any]:
        environment_key = self._environment_key(binding)
        project_id = self._project_id(binding)
        feature = self._find_feature(binding, project_id)
        feature_id = self._positive_id(feature.get("id"), "feature id")
        options = self._feature_options(feature)
        feature_states = self._get_pages(
            self._management_headers(),
            self._path(
                f"environments/{self._segment(environment_key)}/featurestates/",
                query={"feature": feature_id},
            ),
        )
        default_states = [
            state
            for state in feature_states
            if isinstance(state, dict)
            and state.get("identity") is None
            and state.get("feature_segment") is None
        ]
        if len(default_states) != 1:
            raise UnsupportedOperation(
                "Flagsmith default flag state is missing or ambiguous"
            )
        state = default_states[0]
        if state.get("enabled") is not True:
            raise UnsupportedOperation("Flagsmith flag is disabled")
        allocations, base_value = self._state_allocations(state, options)
        if binding.stable_release_id is not None and base_value != str(
            binding.stable_release_id
        ):
            raise UnsupportedOperation(
                "Flagsmith base release differs from the configured stable release"
            )
        experiment = self._active_experiment(binding, environment_key, feature_id)
        active_id: int | None = None
        experiment_status: str | None = None
        experiment_rollout_enabled: bool | None = None
        variations: list[dict[str, str]] = []
        experiment_revision: dict[str, Any] | None = None
        if experiment is not None:
            active_id = self._positive_id(experiment.get("id"), "experiment id")
            detail = self._experiment_detail(binding, environment_key, active_id)
            experiment_status = detail.get("status")
            if experiment_status not in {"created", "running", "paused"}:
                raise UnsupportedOperation("Flagsmith experiment status is unsupported")
            variations, rollout = self._experiment_variations(detail, options)
            experiment_rollout_enabled = rollout["enabled"]
            experiment_revision = {
                "id": active_id,
                "status": experiment_status,
                "rollout_enabled": experiment_rollout_enabled,
                "rollout": rollout,
            }
        normalized = {
            "flag_name": binding.flag_name,
            "allocations": dict(sorted(allocations.items())),
            "active_experiment_id": active_id,
            "experiment_status": experiment_status,
            "experiment_rollout_enabled": experiment_rollout_enabled,
            "variations": variations,
            "stable_release_id": base_value,
        }
        revision_input = {
            "feature_id": feature_id,
            "base_value": base_value,
            "allocations": normalized["allocations"],
            "experiment": experiment_revision,
        }
        normalized["revision"] = hashlib.sha256(
            json.dumps(revision_input, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        return normalized

    def set_allocation(
        self, binding: EnvironmentBinding, release_id: UUID, percentage: int
    ) -> None:
        release = self._uuid_value(str(release_id), "allocation release id")
        if not isinstance(percentage, int) or isinstance(percentage, bool):
            raise UnsupportedOperation("Flagsmith allocation must be an integer")
        self._percent(percentage)
        context = self._allocation_context(binding)
        if release == context["base_value"]:
            raise UnsupportedOperation(
                "The base release cannot be weighted as a variant"
            )
        matching_options = [
            option
            for option in context["options"].values()
            if option["release_id"] == release
        ]
        if len(matching_options) != 1:
            raise UnsupportedOperation(
                "Allocation release must match exactly one existing Flagsmith variant"
            )
        weights = dict(context["option_weights"])
        weights[matching_options[0]["id"]] = percentage
        self._write_allocation(binding, context, weights)

    def restore_snapshot(
        self, binding: EnvironmentBinding, snapshot: dict[str, Any]
    ) -> None:
        required = {
            "flag_name",
            "allocations",
            "stable_release_id",
            "active_experiment_id",
            "experiment_status",
            "revision",
        }
        if not isinstance(snapshot, dict) or not required.issubset(snapshot):
            raise UnsupportedOperation("Flagsmith allocation snapshot is incomplete")
        if snapshot["flag_name"] != binding.flag_name:
            raise UnsupportedOperation("Snapshot flag does not match the binding")
        if (
            snapshot["active_experiment_id"] is not None
            or snapshot["experiment_status"] is not None
        ):
            raise UnsupportedOperation(
                "Snapshot restore is unsupported with an active experiment"
            )
        if (
            not isinstance(snapshot["revision"], str)
            or len(snapshot["revision"]) != 64
            or any(
                char not in "0123456789abcdef" for char in snapshot["revision"].lower()
            )
        ):
            raise UnsupportedOperation(
                "Flagsmith allocation snapshot revision is invalid"
            )

        context = self._allocation_context(binding)
        try:
            snapshot_base = self._uuid_value(
                snapshot["stable_release_id"], "snapshot base release id"
            )
            raw_allocations = snapshot["allocations"]
            if not isinstance(raw_allocations, dict):
                raise UnsupportedOperation("Snapshot allocation map is invalid")
            allocations = {
                self._uuid_value(key, "snapshot allocation release id"): self._percent(
                    value
                )
                for key, value in raw_allocations.items()
            }
        except (TypeError, ValueError):
            raise UnsupportedOperation("Snapshot allocation map is invalid") from None
        if snapshot_base != context["base_value"]:
            raise UnsupportedOperation("Snapshot base release differs from live state")

        option_release_ids = {
            option["release_id"] for option in context["options"].values()
        }
        expected_releases = option_release_ids | {snapshot_base}
        if set(allocations) != expected_releases:
            raise UnsupportedOperation(
                "Snapshot variants do not match the live Flagsmith variants"
            )
        weights = {
            option_id: allocations[option["release_id"]]
            for option_id, option in context["options"].items()
        }
        if sum(weights.values()) + allocations[snapshot_base] != 100:
            raise UnsupportedOperation("Snapshot weights do not total 100 percent")
        self._write_allocation(binding, context, weights)

    def _allocation_context(self, binding: EnvironmentBinding) -> dict[str, Any]:
        if binding.name.strip().casefold() != "production":
            raise UnsupportedOperation(
                "Production allocation changes are supported only in production"
            )
        environment_key = self._environment_key(binding)
        project_id = self._project_id(binding)
        headers = self._management_headers()
        environment = self._request_json(
            "GET",
            self._path(f"environments/{self._segment(environment_key)}/"),
            headers=headers,
        )
        if not isinstance(environment, dict):
            raise FlagsmithUnavailable("Flagsmith environment response is invalid")
        environment_id = self._positive_id(environment.get("id"), "environment id")
        if (
            environment.get("name") != binding.name
            or self._positive_id(environment.get("project"), "environment project id")
            != project_id
        ):
            raise UnsupportedOperation(
                "Flagsmith environment does not match the bound project and name"
            )
        if "minimum_change_request_approvals" not in environment:
            raise UnsupportedOperation(
                "Flagsmith workflow state is unavailable; direct allocation is blocked"
            )
        if environment["minimum_change_request_approvals"] is not None:
            raise UnsupportedOperation(
                "Flagsmith change-request workflow blocks direct allocation"
            )

        features = self._get_pages(
            headers,
            self._path(
                f"projects/{project_id}/features/",
                query={"environment": environment_id},
            ),
        )
        matches = [
            item
            for item in features
            if isinstance(item, dict) and item.get("name") == binding.flag_name
        ]
        if len(matches) != 1:
            raise UnsupportedOperation("Bound Flagsmith flag is missing or ambiguous")
        feature = matches[0]
        feature_id = self._positive_id(feature.get("id"), "feature id")
        if str(feature.get("type", "")).casefold() != "multivariate":
            raise UnsupportedOperation("Bound Flagsmith flag is not multivariate")
        segment_override_count = feature.get("num_segment_overrides")
        if (
            not isinstance(segment_override_count, int)
            or isinstance(segment_override_count, bool)
            or segment_override_count != 0
        ):
            raise UnsupportedOperation(
                "Flagsmith segment overrides must be absent for production allocation"
            )
        identity_overrides = feature.get("num_identity_overrides")
        if identity_overrides is None and self._core_project(headers, project_id):
            identity_overrides = 0
        if not isinstance(identity_overrides, int) or isinstance(
            identity_overrides, bool
        ):
            raise UnsupportedOperation(
                "Flagsmith identity override count is unavailable; allocation is blocked"
            )
        if identity_overrides != 0:
            raise UnsupportedOperation(
                "Flagsmith identity overrides must be absent for production allocation"
            )

        options = self._feature_options(feature)
        live = self._request_json(
            "GET",
            self._future_flag_url(environment_key, feature_id),
            headers=headers,
            url_is_absolute=True,
        )
        if not isinstance(live, dict):
            raise FlagsmithUnavailable("Flagsmith allocation readback is invalid")
        segment_overrides = live.get("segment_overrides")
        if not isinstance(segment_overrides, list) or segment_overrides:
            raise UnsupportedOperation(
                "Flagsmith segment overrides must be absent for production allocation"
            )
        default = live.get("environment_default")
        if not isinstance(default, dict) or default.get("enabled") is not True:
            raise UnsupportedOperation(
                "Flagsmith environment default is missing or disabled"
            )
        raw_value = default.get("value")
        if not isinstance(raw_value, dict) or raw_value.get("type") != "string":
            raise UnsupportedOperation("Flagsmith base release value is unsupported")
        base_value = self._uuid_value(raw_value.get("value"), "base release value")
        if binding.stable_release_id is not None and base_value != str(
            binding.stable_release_id
        ):
            raise UnsupportedOperation(
                "Flagsmith base release differs from the configured stable release"
            )
        if base_value in {option["release_id"] for option in options.values()}:
            raise UnsupportedOperation(
                "Flagsmith base release duplicates a multivariate option"
            )

        raw_variants = default.get("variants")
        if not isinstance(raw_variants, list):
            raise UnsupportedOperation("Flagsmith variant allocation is unavailable")
        option_ids = set(options)
        weights: dict[int, int] = {}
        for item in raw_variants:
            if not isinstance(item, dict):
                raise UnsupportedOperation("Flagsmith variant allocation is invalid")
            option_id = self._positive_id(item.get("id"), "variation option id")
            if option_id in weights or option_id not in option_ids:
                raise UnsupportedOperation(
                    "Flagsmith variant allocations do not match the live options"
                )
            weights[option_id] = self._percent(item.get("weight"))
        if set(weights) != option_ids:
            raise UnsupportedOperation(
                "Flagsmith variant allocations do not include every live option"
            )
        total = sum(weights.values())
        if total > 100:
            raise UnsupportedOperation(
                "Flagsmith variant allocations exceed 100 percent"
            )

        if self._active_experiment(binding, environment_key, feature_id) is not None:
            raise UnsupportedOperation(
                "An active Flagsmith experiment blocks production allocation"
            )
        allocations = {
            option["release_id"]: weights[option_id]
            for option_id, option in options.items()
        }
        allocations[base_value] = 100 - total
        return {
            "environment_key": environment_key,
            "feature_id": feature_id,
            "options": options,
            "option_weights": weights,
            "base_value": base_value,
            "allocations": allocations,
        }

    def _write_allocation(
        self,
        binding: EnvironmentBinding,
        before: dict[str, Any],
        weights: dict[int, int],
    ) -> None:
        options = before["options"]
        if set(weights) != set(options):
            raise UnsupportedOperation(
                "Allocation update must include every Flagsmith variant"
            )
        if sum(weights.values()) > 100:
            raise UnsupportedOperation(
                "Flagsmith variant allocations exceed 100 percent"
            )
        expected = {
            option["release_id"]: weights[option_id]
            for option_id, option in options.items()
        }
        base_value = before["base_value"]
        expected[base_value] = 100 - sum(weights.values())
        body = {
            "environment_default": {
                "variants": [
                    {"id": option_id, "weight": weights[option_id]}
                    for option_id in sorted(options)
                ]
            }
        }
        # This pinned experimental route has no compare-and-swap token. The
        # caller must recheck its approved operation hash before entering here.
        self._request_json(
            "PATCH",
            self._future_flag_url(before["environment_key"], before["feature_id"]),
            headers=self._management_headers(),
            body=body,
            url_is_absolute=True,
        )
        after = self._allocation_context(binding)
        if (
            after["base_value"] != base_value
            or after["allocations"] != expected
            or after["options"] != options
        ):
            raise FlagsmithUnavailable(
                "Flagsmith allocation readback differs from the approved target; inspect state"
            )

    def evaluate_identities(
        self, binding: EnvironmentBinding, identities: list[str]
    ) -> dict[str, str]:
        if len(identities) > 100:
            raise UnsupportedOperation(
                "At most 100 Flagsmith identities can be evaluated at once"
            )
        environment_key = self._environment_key(binding)
        results: dict[str, str] = {}
        headers = {
            "Accept": "application/json",
            "X-Environment-Key": environment_key,
        }
        for identity in identities:
            if not identity or len(identity) > 200:
                raise UnsupportedOperation("Flagsmith identity is empty or too long")
            response = self._request_json(
                "GET",
                self._path(
                    "identities/",
                    query={
                        "identifier": identity,
                        "transient": "true",
                        "feature": binding.flag_name,
                    },
                ),
                headers=headers,
            )
            if not isinstance(response, dict) or "feature_state_value" not in response:
                raise FlagsmithUnavailable(
                    "Flagsmith identity evaluation response is invalid"
                )
            value = self._uuid_value(
                response.get("feature_state_value"), "identity flag value"
            )
            results[identity] = value
        return results

    def prepare_experiment(
        self,
        binding: EnvironmentBinding,
        experiment_snapshot: dict[str, Any],
    ) -> dict[str, Any]:
        """Build an exact upstream POST body from an approved local experiment."""
        self._require_staging(binding)
        required = {
            "experiment_id",
            "name",
            "hypothesis",
            "primary_metric",
            "expected_direction",
            "control_release_id",
            "treatment_release_id",
            "treatment_key",
        }
        if not required.issubset(experiment_snapshot):
            raise UnsupportedOperation(
                "Experiment snapshot is missing native preparation fields"
            )
        try:
            control_release_id = str(
                UUID(str(experiment_snapshot["control_release_id"]))
            )
            treatment_release_id = str(
                UUID(str(experiment_snapshot["treatment_release_id"]))
            )
        except (TypeError, ValueError):
            raise UnsupportedOperation("Experiment release IDs must be UUIDs") from None
        if control_release_id == treatment_release_id:
            raise UnsupportedOperation(
                "Experiment control and treatment releases must differ"
            )
        hypothesis = experiment_snapshot["hypothesis"]
        metric_key = experiment_snapshot["primary_metric"]
        expected_direction = experiment_snapshot["expected_direction"]
        treatment_key = experiment_snapshot["treatment_key"]
        if not isinstance(hypothesis, str) or not hypothesis.strip():
            raise UnsupportedOperation("Experiment hypothesis is required")
        if not isinstance(metric_key, str) or not metric_key.strip():
            raise UnsupportedOperation("Experiment primary metric is required")
        if expected_direction not in {"increase", "decrease"}:
            raise UnsupportedOperation("Experiment expected direction is unsupported")
        if not isinstance(treatment_key, str) or not treatment_key.strip():
            raise UnsupportedOperation("Experiment treatment key is required")
        if treatment_key == "control":
            raise UnsupportedOperation("Flagsmith reserves the control variation key")

        environment_key = self._environment_key(binding)
        feature = self._find_feature(binding, self._project_id(binding))
        feature_id = self._positive_id(feature.get("id"), "feature id")
        options = self._feature_options(feature)
        feature_states = self._get_pages(
            self._management_headers(),
            self._path(
                f"environments/{self._segment(environment_key)}/featurestates/",
                query={"feature": feature_id},
            ),
        )
        default_states = [
            state
            for state in feature_states
            if isinstance(state, dict)
            and state.get("identity") is None
            and state.get("feature_segment") is None
        ]
        if len(default_states) != 1:
            raise UnsupportedOperation(
                "Flagsmith default flag state is missing or ambiguous"
            )
        state = default_states[0]
        if state.get("enabled") is not True:
            raise UnsupportedOperation("Flagsmith flag is disabled")
        allocations, base_value = self._state_allocations(state, options)
        if base_value != control_release_id:
            raise UnsupportedOperation(
                "Flagsmith default value does not match the control release"
            )
        if not self._control_only_allocations(allocations, control_release_id):
            raise UnsupportedOperation(
                "Flagsmith treatment is allocated outside the experiment"
            )
        treatment_options = [
            option
            for option in options.values()
            if option["release_id"] == treatment_release_id
            and option["key"] == treatment_key
        ]
        if len(treatment_options) != 1:
            raise UnsupportedOperation(
                "Flagsmith treatment key does not map uniquely to treatment release"
            )

        metrics = self._get_pages(
            self._management_headers(),
            self._path(
                f"environments/{self._segment(environment_key)}/experiment-metrics/"
            ),
        )
        matching_metrics = [
            metric
            for metric in metrics
            if isinstance(metric, dict)
            and metric.get("name") == metric_key
            and isinstance(metric.get("definition"), dict)
            and metric["definition"].get("event") == metric_key
        ]
        if len(matching_metrics) != 1:
            raise UnsupportedOperation(
                "Matching Flagsmith occurrence metric is missing or ambiguous"
            )
        metric = matching_metrics[0]
        if metric.get("aggregation") != "occurrence":
            raise UnsupportedOperation(
                "Flagsmith primary metric must use occurrence aggregation"
            )
        if (expected_direction, metric.get("direction")) not in {
            ("increase", "up"),
            ("decrease", "down"),
        }:
            raise UnsupportedOperation(
                "Experiment direction does not match the Flagsmith metric"
            )
        metric_id = self._positive_id(metric.get("id"), "metric id")
        option = treatment_options[0]
        local_id = str(experiment_snapshot["experiment_id"])
        try:
            UUID(local_id)
        except (TypeError, ValueError):
            raise UnsupportedOperation("Local experiment ID must be a UUID") from None
        name = experiment_snapshot["name"]
        if name != f"heimdall-{local_id}":
            raise UnsupportedOperation(
                "Native experiment name must match the local experiment ID"
            )
        if len(name) > 255:
            raise UnsupportedOperation("Experiment name exceeds the Flagsmith limit")
        return {
            "body": {
                "feature": feature_id,
                "name": name,
                "hypothesis": hypothesis,
                "metrics": [
                    {"metric": metric_id, "expected_direction": expected_direction}
                ],
                "experiment_rollout": {
                    "enabled": False,
                    "rollout_percentage": 100,
                    "feature_state_value": {
                        "type": "string",
                        "value": control_release_id,
                    },
                    "multivariate_feature_state_values": [
                        {
                            "multivariate_feature_option": option["id"],
                            "percentage_allocation": 50,
                        }
                    ],
                },
            },
            "binding": {
                "control_release_id": control_release_id,
                "treatment_release_id": treatment_release_id,
                "treatment_key": treatment_key,
                "primary_metric": metric_key,
                "expected_direction": expected_direction,
            },
        }

    def create_experiment(
        self,
        binding: EnvironmentBinding,
        proposal: dict[str, Any],
    ) -> dict[str, Any]:
        self._require_staging(binding)
        feature, metric, variation = self._validate_experiment_plan(binding, proposal)
        environment_key = self._environment_key(binding)
        body = proposal["body"]
        existing = self._find_active_experiment_by_name(
            binding, environment_key, body["name"], feature["id"]
        )
        if existing is not None:
            raise UnsupportedOperation(
                "A matching Flagsmith experiment already exists; reconcile it before retrying"
            )
        if self._active_experiment(binding, environment_key, feature["id"]) is not None:
            raise UnsupportedOperation(
                "An active Flagsmith experiment already targets the bound flag"
            )
        try:
            response = self._request_json(
                "POST",
                self._path(
                    f"environments/{self._segment(environment_key)}/experiments/"
                ),
                headers=self._management_headers(),
                body=body,
            )
        except FlagsmithUnavailable:
            # A lost response may follow a successful create. Do not repeat POST.
            reconciled = self._find_active_experiment_by_name(
                binding, environment_key, body["name"], feature["id"]
            )
            if reconciled is not None:
                return {
                    "flagsmith_experiment_id": self._positive_id(
                        reconciled.get("id"), "experiment id"
                    ),
                    "status": reconciled.get("status"),
                    "flagsmith_metric_id": metric["id"],
                    "metric_key": metric["definition"]["event"],
                    "variations": [variation],
                    "verified": False,
                    "reconciliation_required": True,
                }
            raise
        if not isinstance(response, dict):
            raise FlagsmithUnavailable(
                "Flagsmith experiment create response is invalid"
            )
        try:
            experiment_id = self._positive_id(response.get("id"), "experiment id")
        except UnsupportedOperation:
            reconciled = self._find_active_experiment_by_name(
                binding, environment_key, body["name"], feature["id"]
            )
            if reconciled is not None:
                return {
                    "flagsmith_experiment_id": self._positive_id(
                        reconciled.get("id"), "experiment id"
                    ),
                    "status": reconciled.get("status"),
                    "flagsmith_metric_id": metric["id"],
                    "metric_key": metric["definition"]["event"],
                    "variations": [variation],
                    "verified": False,
                    "reconciliation_required": True,
                }
            raise
        result = self._verify_experiment_readback(
            binding,
            environment_key,
            experiment_id,
            body,
            feature,
            metric,
            variation,
            expected_status="created",
        )
        return result

    def verify_created_experiment(
        self,
        binding: EnvironmentBinding,
        proposal: dict[str, Any],
        experiment_id: int,
    ) -> dict[str, Any]:
        self._require_staging(binding)
        feature, metric, variation = self._validate_experiment_plan(binding, proposal)
        return self._verify_experiment_readback(
            binding,
            self._environment_key(binding),
            self._positive_id(experiment_id, "experiment id"),
            proposal["body"],
            feature,
            metric,
            variation,
            expected_status="created",
        )

    def start_experiment(
        self, binding: EnvironmentBinding, experiment_id: int
    ) -> dict[str, Any]:
        self._require_staging(binding)
        environment_key = self._environment_key(binding)
        detail = self._experiment_detail(binding, environment_key, experiment_id)
        self._assert_bound_experiment(binding, detail)
        status = detail.get("status")
        if status == "running":
            return self._experiment_summary(detail, "running")
        if status != "created":
            raise UnsupportedOperation(
                "Only a created Flagsmith experiment can be started"
            )
        self._experiment_summary(detail, "created")
        self._request_json(
            "POST",
            self._path(
                f"environments/{self._segment(environment_key)}/experiments/{experiment_id}/start/"
            ),
            headers=self._management_headers(),
            body={},
        )
        readback = self._experiment_detail(binding, environment_key, experiment_id)
        return self._experiment_summary(readback, "running")

    def pause_experiment(
        self, binding: EnvironmentBinding, experiment_id: int
    ) -> dict[str, Any]:
        self._require_staging(binding)
        environment_key = self._environment_key(binding)
        detail = self._experiment_detail(binding, environment_key, experiment_id)
        self._assert_bound_experiment(binding, detail)
        status = detail.get("status")
        if status == "paused":
            return self._experiment_summary(detail, "paused")
        if status != "running":
            raise UnsupportedOperation(
                "Only a running Flagsmith experiment can be paused"
            )
        self._experiment_summary(detail, "running")
        self._request_json(
            "POST",
            self._path(
                f"environments/{self._segment(environment_key)}/experiments/{experiment_id}/pause/"
            ),
            headers=self._management_headers(),
            body={},
        )
        readback = self._experiment_detail(binding, environment_key, experiment_id)
        return self._experiment_summary(readback, "paused")

    def complete_experiment(
        self,
        binding: EnvironmentBinding,
        experiment_id: int,
        rollout_decision: str,
    ) -> dict[str, Any]:
        raise UnsupportedOperation(
            "Flagsmith experiment completion requires a separately approved rollout decision"
        )

    def get_results(
        self, binding: EnvironmentBinding, experiment_id: int
    ) -> dict[str, Any]:
        environment_key = self._environment_key(binding)
        experiment_id = self._positive_id(experiment_id, "experiment id")
        detail = self._experiment_detail(binding, environment_key, experiment_id)
        self._assert_bound_experiment(binding, detail)
        response = self._request_json(
            "GET",
            self._path(
                f"environments/{self._segment(environment_key)}/experiments/{experiment_id}/results/"
            ),
            headers=self._management_headers(),
        )
        if not isinstance(response, dict) or "results" not in response:
            raise FlagsmithUnavailable("Flagsmith results response is invalid")
        return {
            "flagsmith_experiment_id": experiment_id,
            "results": response["results"],
        }

    def _validate_experiment_plan(
        self, binding: EnvironmentBinding, plan: dict[str, Any]
    ) -> tuple[dict[str, Any], dict[str, Any], dict[str, str]]:
        if set(plan) != {"body", "binding"}:
            raise UnsupportedOperation("Native experiment plan envelope is invalid")
        body = plan.get("body")
        binding_map = plan.get("binding")
        if not isinstance(body, dict) or not isinstance(binding_map, dict):
            raise UnsupportedOperation("Native experiment plan envelope is invalid")
        if set(binding_map) != {
            "control_release_id",
            "treatment_release_id",
            "treatment_key",
            "primary_metric",
            "expected_direction",
        }:
            raise UnsupportedOperation("Native experiment release mapping is invalid")
        try:
            expected_control = str(UUID(binding_map["control_release_id"]))
            expected_treatment = str(UUID(binding_map["treatment_release_id"]))
        except (TypeError, ValueError):
            raise UnsupportedOperation(
                "Native experiment release mapping has invalid UUIDs"
            ) from None
        if expected_control == expected_treatment:
            raise UnsupportedOperation(
                "Native experiment control and treatment must differ"
            )
        treatment_key = binding_map["treatment_key"]
        primary_metric = binding_map["primary_metric"]
        expected_direction = binding_map["expected_direction"]
        if (
            not isinstance(treatment_key, str)
            or not treatment_key.strip()
            or treatment_key == "control"
        ):
            raise UnsupportedOperation("Native experiment treatment key is invalid")
        if not isinstance(primary_metric, str) or not primary_metric.strip():
            raise UnsupportedOperation("Native experiment primary metric is invalid")
        if expected_direction not in {"increase", "decrease"}:
            raise UnsupportedOperation(
                "Native experiment expected direction is invalid"
            )
        if set(body) != {
            "feature",
            "name",
            "hypothesis",
            "metrics",
            "experiment_rollout",
        }:
            raise UnsupportedOperation("Native experiment plan has unsupported fields")
        environment_key = self._environment_key(binding)
        feature = self._find_feature(binding, self._project_id(binding))
        feature_id = self._positive_id(feature.get("id"), "feature id")
        if body.get("feature") != feature_id:
            raise UnsupportedOperation(
                "Native plan feature does not match the bound flag"
            )
        options = self._feature_options(feature)
        rollout = body.get("experiment_rollout")
        if not isinstance(rollout, dict) or set(rollout) - {
            "enabled",
            "rollout_percentage",
            "feature_state_value",
            "multivariate_feature_state_values",
            "audience",
        }:
            raise UnsupportedOperation(
                "Native experiment rollout has unsupported fields"
            )
        if (
            rollout.get("enabled") is not False
            or self._percent(rollout.get("rollout_percentage")) != 100
        ):
            raise UnsupportedOperation(
                "Native experiment must remain disabled before approved start"
            )
        audience = rollout.get("audience")
        if audience not in (None, {"match": "any", "segment_ids": []}):
            raise UnsupportedOperation(
                "Targeted Flagsmith experiment audiences are unsupported"
            )
        base = rollout.get("feature_state_value")
        if not isinstance(base, dict) or base.get("type") != "string":
            raise UnsupportedOperation(
                "Experiment control value must be a string release UUID"
            )
        control = self._uuid_value(base.get("value"), "control release value")
        if control != expected_control:
            raise UnsupportedOperation(
                "Approved control mapping differs from the native body"
            )
        state_rows = self._get_pages(
            self._management_headers(),
            self._path(
                f"environments/{self._segment(environment_key)}/featurestates/",
                query={"feature": feature_id},
            ),
        )
        defaults = [
            row
            for row in state_rows
            if isinstance(row, dict)
            and row.get("identity") is None
            and row.get("feature_segment") is None
        ]
        if len(defaults) != 1 or defaults[0].get("enabled") is not True:
            raise UnsupportedOperation(
                "Flagsmith default flag state is missing or disabled"
            )
        allocations, base_value = self._state_allocations(defaults[0], options)
        if base_value != control or not self._control_only_allocations(
            allocations, control
        ):
            raise UnsupportedOperation(
                "Flagsmith staging allocation must remain entirely on control"
            )

        mv_values = rollout.get("multivariate_feature_state_values")
        if not isinstance(mv_values, list) or len(mv_values) != 1:
            raise UnsupportedOperation(
                "Native P0 experiment requires one treatment variation"
            )
        mv = mv_values[0]
        if not isinstance(mv, dict) or set(mv) != {
            "multivariate_feature_option",
            "percentage_allocation",
        }:
            raise UnsupportedOperation(
                "Native treatment variation shape is unsupported"
            )
        option_id = self._positive_id(
            mv.get("multivariate_feature_option"), "variation option id"
        )
        if self._percent(mv.get("percentage_allocation")) != 50:
            raise UnsupportedOperation("Native P0 treatment allocation must be 50%")
        option = options.get(option_id)
        if (
            option is None
            or option["release_id"] != expected_treatment
            or option["key"] != treatment_key
        ):
            raise UnsupportedOperation(
                "Approved treatment mapping differs from the live variation"
            )
        metric_entries = body.get("metrics")
        if not isinstance(metric_entries, list) or len(metric_entries) != 1:
            raise UnsupportedOperation(
                "Native P0 experiment requires one primary metric"
            )
        metric_entry = metric_entries[0]
        if not isinstance(metric_entry, dict) or set(metric_entry) != {
            "metric",
            "expected_direction",
        }:
            raise UnsupportedOperation(
                "Native experiment metric reference is unsupported"
            )
        metric_id = self._positive_id(metric_entry.get("metric"), "metric id")
        if metric_entry.get("expected_direction") not in {"increase", "decrease"}:
            raise UnsupportedOperation(
                "Native metric expected direction is unsupported"
            )
        metrics = self._get_pages(
            self._management_headers(),
            self._path(
                f"environments/{self._segment(environment_key)}/experiment-metrics/"
            ),
        )
        metric_matches = [
            item
            for item in metrics
            if isinstance(item, dict) and item.get("id") == metric_id
        ]
        if len(metric_matches) != 1:
            raise UnsupportedOperation(
                "Native experiment metric is missing from this environment"
            )
        metric = metric_matches[0]
        if metric.get("aggregation") != "occurrence" or not isinstance(
            metric.get("definition"), dict
        ):
            raise UnsupportedOperation(
                "Native primary metric must be a verified occurrence metric"
            )
        event = metric["definition"].get("event")
        if not isinstance(event, str) or not event:
            raise UnsupportedOperation("Native occurrence metric event is missing")
        if metric.get("name") != event:
            raise UnsupportedOperation(
                "Native primary metric name and event must match"
            )
        if metric.get("name") != primary_metric or event != primary_metric:
            raise UnsupportedOperation(
                "Approved primary metric differs from the live metric"
            )
        expected_direction = metric_entry["expected_direction"]
        if expected_direction != binding_map["expected_direction"]:
            raise UnsupportedOperation(
                "Approved metric direction differs from the native body"
            )
        if (expected_direction, metric.get("direction")) not in {
            ("increase", "up"),
            ("decrease", "down"),
        }:
            raise UnsupportedOperation(
                "Native metric expected direction does not match its metric"
            )
        if not isinstance(body.get("name"), str) or not body["name"].strip():
            raise UnsupportedOperation("Native experiment name is required")
        if (
            not isinstance(body.get("hypothesis"), str)
            or not body["hypothesis"].strip()
        ):
            raise UnsupportedOperation("Native experiment hypothesis is required")
        variation = {"key": option["key"], "release_id": option["release_id"]}
        return feature, {**metric, "id": metric_id}, variation

    def _verify_experiment_readback(
        self,
        binding: EnvironmentBinding,
        environment_key: str,
        experiment_id: int,
        plan: dict[str, Any],
        feature: dict[str, Any],
        metric: dict[str, Any],
        variation: dict[str, str],
        expected_status: str,
    ) -> dict[str, Any]:
        rollout_enabled: bool | None = None
        try:
            detail = self._experiment_detail(binding, environment_key, experiment_id)
            raw_rollout = detail.get("experiment_rollout")
            if isinstance(raw_rollout, dict) and isinstance(
                raw_rollout.get("enabled"), bool
            ):
                rollout_enabled = raw_rollout["enabled"]
            variations, rollout = self._experiment_variations(
                detail, self._feature_options(feature)
            )
            rollout_enabled = rollout["enabled"]
            metric_ids = self._readback_metric_ids(detail.get("metrics"))
            readback_feature = detail.get("feature")
            verified = (
                detail.get("status") == expected_status
                and isinstance(readback_feature, dict)
                and self._positive_id(readback_feature.get("id"), "feature id")
                == feature["id"]
                and metric["id"] in metric_ids
                and variations == [variation]
                and rollout.get("feature_state_value", {}).get("value")
                == plan["experiment_rollout"]["feature_state_value"]["value"]
            )
            return {
                "flagsmith_experiment_id": experiment_id,
                "status": detail.get("status"),
                "flagsmith_metric_id": metric["id"],
                "metric_key": metric["definition"]["event"],
                "variations": variations,
                "rollout_enabled": rollout_enabled,
                "verified": verified,
                "reconciliation_required": not verified,
            }
        except (
            FlagsmithUnavailable,
            UnsupportedOperation,
            KeyError,
            TypeError,
            ValueError,
        ):
            return {
                "flagsmith_experiment_id": experiment_id,
                "status": expected_status,
                "flagsmith_metric_id": metric["id"],
                "metric_key": metric["definition"]["event"],
                "variations": [variation],
                "rollout_enabled": rollout_enabled,
                "verified": False,
                "reconciliation_required": True,
            }

    def _experiment_variations(
        self, experiment: dict[str, Any], options: dict[int, dict[str, Any]]
    ) -> tuple[list[dict[str, str]], dict[str, Any]]:
        rollout = experiment.get("experiment_rollout")
        status = experiment.get("status")
        expected_enabled = status in {"running", "paused"}
        if (
            status not in {"created", "running", "paused"}
            or not isinstance(rollout, dict)
            or not isinstance(rollout.get("enabled"), bool)
            or rollout["enabled"] is not expected_enabled
        ):
            raise UnsupportedOperation("Flagsmith experiment rollout is unavailable")
        audience = rollout.get("audience")
        if audience not in (
            None,
            {"match": "any", "segment_ids": []},
            {"match": "any", "segments": []},
        ):
            raise UnsupportedOperation(
                "Targeted Flagsmith experiment audience is unsupported"
            )
        base = rollout.get("feature_state_value")
        if not isinstance(base, dict) or base.get("type") != "string":
            raise UnsupportedOperation(
                "Flagsmith experiment control value is unsupported"
            )
        self._uuid_value(base.get("value"), "experiment control value")
        variants = rollout.get("multivariate_feature_state_values")
        if not isinstance(variants, list):
            raise UnsupportedOperation(
                "Flagsmith experiment variations are unavailable"
            )
        normalized: list[dict[str, str]] = []
        for variant in variants:
            if not isinstance(variant, dict):
                raise UnsupportedOperation("Flagsmith experiment variation is invalid")
            option_id = self._positive_id(
                variant.get("multivariate_feature_option"), "variation option id"
            )
            option = options.get(option_id)
            if option is None:
                raise UnsupportedOperation(
                    "Flagsmith experiment references an unknown variation"
                )
            self._percent(variant.get("percentage_allocation"))
            normalized.append(
                {"key": option["key"], "release_id": option["release_id"]}
            )
        normalized.sort(key=lambda item: item["key"])
        self._percent(rollout.get("rollout_percentage"))
        return normalized, rollout

    def _experiment_summary(
        self, detail: dict[str, Any], expected_status: str
    ) -> dict[str, Any]:
        experiment_id = self._positive_id(detail.get("id"), "experiment id")
        status = detail.get("status")
        rollout = detail.get("experiment_rollout")
        expected_enabled = expected_status in {"running", "paused"}
        if (
            status != expected_status
            or not isinstance(rollout, dict)
            or not isinstance(rollout.get("enabled"), bool)
            or rollout["enabled"] is not expected_enabled
        ):
            raise FlagsmithUnavailable(
                "Flagsmith experiment status or rollout readback did not match"
            )
        return {
            "flagsmith_experiment_id": experiment_id,
            "status": status,
            "rollout_enabled": rollout["enabled"],
            "label": "Paused (keeps rollout override)"
            if status == "paused"
            else status,
            "rollout_override_retained": status == "paused",
        }

    def _active_experiment(
        self, binding: EnvironmentBinding, environment_key: str, feature_id: int
    ) -> dict[str, Any] | None:
        experiments = self._get_pages(
            self._management_headers(),
            self._path(
                f"environments/{self._segment(environment_key)}/experiments/",
                query={"q": binding.flag_name},
            ),
        )
        active = [
            experiment
            for experiment in experiments
            if isinstance(experiment, dict)
            and isinstance(experiment.get("feature"), dict)
            and experiment["feature"].get("id") == feature_id
            and experiment.get("status") in {"created", "running", "paused"}
        ]
        if len(active) > 1:
            raise UnsupportedOperation(
                "Multiple active Flagsmith experiments target the flag"
            )
        return active[0] if active else None

    def _find_active_experiment_by_name(
        self,
        binding: EnvironmentBinding,
        environment_key: str,
        name: str,
        feature_id: int,
    ) -> dict[str, Any] | None:
        experiments = self._get_pages(
            self._management_headers(),
            self._path(
                f"environments/{self._segment(environment_key)}/experiments/",
                query={"q": name},
            ),
        )
        matches = [
            experiment
            for experiment in experiments
            if isinstance(experiment, dict)
            and experiment.get("name") == name
            and experiment.get("status") in {"created", "running", "paused"}
            and isinstance(experiment.get("feature"), dict)
            and experiment["feature"].get("id") == feature_id
        ]
        if len(matches) > 1:
            raise UnsupportedOperation(
                "Multiple matching Flagsmith experiments require reconciliation"
            )
        return matches[0] if matches else None

    def _experiment_detail(
        self, binding: EnvironmentBinding, environment_key: str, experiment_id: int
    ) -> dict[str, Any]:
        experiment_id = self._positive_id(experiment_id, "experiment id")
        response = self._request_json(
            "GET",
            self._path(
                f"environments/{self._segment(environment_key)}/experiments/{experiment_id}/"
            ),
            headers=self._management_headers(),
        )
        if (
            not isinstance(response, dict)
            or self._positive_id(response.get("id"), "experiment id") != experiment_id
        ):
            raise FlagsmithUnavailable("Flagsmith experiment readback is invalid")
        return response

    def _assert_bound_experiment(
        self, binding: EnvironmentBinding, detail: dict[str, Any]
    ) -> None:
        feature = detail.get("feature")
        if not isinstance(feature, dict):
            raise UnsupportedOperation("Flagsmith experiment has no bound feature")
        bound_feature = self._find_feature(binding, self._project_id(binding))
        if (
            feature.get("id")
            != self._positive_id(bound_feature.get("id"), "feature id")
            or feature.get("name") != binding.flag_name
        ):
            raise UnsupportedOperation(
                "Flagsmith experiment does not target the bound flag"
            )

    def _find_feature(
        self, binding: EnvironmentBinding, project_id: int
    ) -> dict[str, Any]:
        features = self._get_pages(
            self._management_headers(),
            self._path(f"projects/{project_id}/features/"),
        )
        matches = [
            feature
            for feature in features
            if isinstance(feature, dict) and feature.get("name") == binding.flag_name
        ]
        if len(matches) != 1:
            raise UnsupportedOperation("Bound Flagsmith flag is missing or ambiguous")
        if str(matches[0].get("type", "")).upper() != "MULTIVARIATE":
            raise UnsupportedOperation("Bound Flagsmith flag is not multivariate")
        return matches[0]

    def _feature_options(self, feature: dict[str, Any]) -> dict[int, dict[str, Any]]:
        raw_options = feature.get("multivariate_options")
        if not isinstance(raw_options, list) or not raw_options:
            raise UnsupportedOperation("Flagsmith flag has no multivariate options")
        options: dict[int, dict[str, Any]] = {}
        keys: set[str] = set()
        releases: set[str] = set()
        for raw in raw_options:
            if not isinstance(raw, dict):
                raise UnsupportedOperation("Flagsmith variation option is invalid")
            option_id = self._positive_id(raw.get("id"), "variation option id")
            key = raw.get("key")
            if not isinstance(key, str) or not key.strip() or key in keys:
                raise UnsupportedOperation(
                    "Flagsmith variations must have unique non-empty keys"
                )
            if key == "control":
                raise UnsupportedOperation(
                    "Flagsmith reserves the control variation key"
                )
            value = self._option_value(raw)
            release_id = self._uuid_value(value, "variation release value")
            if release_id in releases:
                raise UnsupportedOperation(
                    "Flagsmith variations must map to unique release UUIDs"
                )
            options[option_id] = {"id": option_id, "key": key, "release_id": release_id}
            keys.add(key)
            releases.add(release_id)
        return options

    def _state_allocations(
        self,
        state: dict[str, Any],
        options: dict[int, dict[str, Any]],
    ) -> tuple[dict[str, int], str]:
        base_value = self._uuid_value(
            state.get("feature_state_value"), "default release value"
        )
        values = state.get("multivariate_feature_state_values", [])
        if not isinstance(values, list):
            raise UnsupportedOperation(
                "Flagsmith multivariate allocation shape is unsupported"
            )
        if base_value in {option["release_id"] for option in options.values()}:
            raise UnsupportedOperation(
                "Flagsmith base release duplicates a multivariate option"
            )
        allocations: dict[str, int] = {
            option["release_id"]: 0 for option in options.values()
        }
        allocations[base_value] = 0
        total = 0
        for item in values:
            if not isinstance(item, dict):
                raise UnsupportedOperation(
                    "Flagsmith multivariate allocation entry is invalid"
                )
            raw_option = item.get("multivariate_feature_option")
            option_id = (
                raw_option.get("id") if isinstance(raw_option, dict) else raw_option
            )
            option_id = self._positive_id(option_id, "variation option id")
            option = options.get(option_id)
            if option is None:
                raise UnsupportedOperation(
                    "Flagsmith state references an unknown variation"
                )
            percentage = self._percent(item.get("percentage_allocation"))
            total += percentage
            allocations[option["release_id"]] = (
                allocations.get(option["release_id"], 0) + percentage
            )
        if total > 100:
            raise UnsupportedOperation("Flagsmith multivariate allocations exceed 100%")
        allocations[base_value] = allocations.get(base_value, 0) + 100 - total
        return allocations, base_value

    @staticmethod
    def _control_only_allocations(allocations: dict[str, int], control: str) -> bool:
        return allocations.get(control) == 100 and all(
            release_id == control or percentage == 0
            for release_id, percentage in allocations.items()
        )

    @staticmethod
    def _option_value(option: dict[str, Any]) -> Any:
        value_type = option.get("type")
        if value_type in {"string", "unicode"}:
            return option.get("string_value")
        if value_type == "integer":
            return option.get("integer_value")
        if value_type == "boolean":
            return option.get("boolean_value")
        if "value" in option:
            return option.get("value")
        raise UnsupportedOperation("Flagsmith variation value type is unsupported")

    def _get_pages(
        self, headers: Mapping[str, str], path: str, max_pages: int = 100
    ) -> list[Any]:
        url = self._url(path)
        rows: list[Any] = []
        for _ in range(max_pages):
            payload = self._request_json(
                "GET", url, headers=headers, url_is_absolute=True
            )
            if isinstance(payload, list):
                rows.extend(payload)
                return rows
            if not isinstance(payload, dict) or not isinstance(
                payload.get("results"), list
            ):
                raise FlagsmithUnavailable("Flagsmith list response is invalid")
            rows.extend(payload["results"])
            next_url = payload.get("next")
            if next_url is None:
                return rows
            if not isinstance(next_url, str):
                raise FlagsmithUnavailable("Flagsmith pagination response is invalid")
            absolute_next = urllib.parse.urljoin(url, next_url)
            if not self._same_api_origin(absolute_next):
                raise FlagsmithUnavailable(
                    "Flagsmith pagination escaped the configured API origin"
                )
            url = absolute_next
        raise FlagsmithUnavailable("Flagsmith list exceeded the pagination limit")

    def _request_json(
        self,
        method: str,
        path: str,
        headers: Mapping[str, str],
        body: dict[str, Any] | None = None,
        *,
        url_is_absolute: bool = False,
    ) -> Any:
        url = path if url_is_absolute else self._url(path)
        payload = (
            json.dumps(body, separators=(",", ":"), allow_nan=False).encode()
            if body is not None
            else None
        )
        request_headers = dict(headers)
        request_headers.setdefault("Accept", "application/json")
        if payload is not None:
            request_headers.setdefault("Content-Type", "application/json")
        try:
            status, response_body = self.transport.request(
                method, url, request_headers, payload, self.timeout
            )
        except (urllib.error.URLError, TimeoutError, OSError):
            raise FlagsmithUnavailable("Flagsmith API request failed") from None
        if status < 200 or status >= 300:
            raise FlagsmithUnavailable(
                f"Flagsmith API request failed with HTTP {status}"
            )
        if not response_body:
            return None
        try:
            return json.loads(response_body)
        except (json.JSONDecodeError, UnicodeDecodeError, TypeError):
            raise FlagsmithUnavailable("Flagsmith returned invalid JSON") from None

    def _management_headers(self) -> dict[str, str]:
        token = self.secret_resolver.resolve(self.management_token_ref)
        if not token:
            raise FlagsmithUnavailable(
                "Configured Flagsmith management credential is unavailable"
            )
        return {
            "Accept": "application/json",
            "Authorization": f"{self.management_auth_scheme} {token}",
        }

    def _environment_key(self, binding: EnvironmentBinding) -> str:
        if not binding.environment_key_ref:
            raise FlagsmithUnavailable(
                "Flagsmith environment key reference is not configured"
            )
        value = self.secret_resolver.resolve(binding.environment_key_ref)
        if not value:
            raise FlagsmithUnavailable(
                "Configured Flagsmith environment key is unavailable"
            )
        return value

    @staticmethod
    def _project_id(binding: EnvironmentBinding) -> int:
        value = binding.flagsmith_project_id
        if not isinstance(value, str) or not value.isdigit() or int(value) <= 0:
            raise FlagsmithUnavailable("Flagsmith project ID is not configured")
        return int(value)

    def _core_project(self, headers: dict[str, str], project_id: Any) -> bool:
        project = self._request_json(
            "GET", self._path(f"projects/{project_id}/"), headers=headers
        )
        return isinstance(project, dict) and project.get("enable_dynamo_db") is False

    @staticmethod
    def _readback_metric_ids(metrics: Any) -> list[int]:
        if not isinstance(metrics, list):
            return []
        ids: list[int] = []
        for item in metrics:
            if not isinstance(item, dict):
                continue
            value = item.get("metric")
            if isinstance(value, dict):
                value = value.get("id")
            if isinstance(value, int) and not isinstance(value, bool) and value > 0:
                ids.append(value)
        return ids

    @staticmethod
    def _positive_id(value: Any, label: str) -> int:
        if isinstance(value, bool):
            raise UnsupportedOperation(f"Flagsmith {label} is invalid")
        try:
            parsed = int(value)
        except (TypeError, ValueError, OverflowError):
            raise UnsupportedOperation(f"Flagsmith {label} is invalid") from None
        if parsed <= 0 or str(parsed) != str(value):
            raise UnsupportedOperation(f"Flagsmith {label} is invalid")
        return parsed

    @staticmethod
    def _percent(value: Any) -> int:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise UnsupportedOperation("Flagsmith percentage is invalid")
        if not 0 <= value <= 100 or int(value) != value:
            raise UnsupportedOperation(
                "Fractional or out-of-range Flagsmith percentages are unsupported"
            )
        return int(value)

    @staticmethod
    def _uuid_value(value: Any, label: str) -> str:
        if not isinstance(value, str):
            raise UnsupportedOperation(f"Flagsmith {label} is not a UUID string")
        try:
            return str(UUID(value))
        except (TypeError, ValueError):
            raise UnsupportedOperation(
                f"Flagsmith {label} is not a UUID string"
            ) from None

    @staticmethod
    def _segment(value: str) -> str:
        return urllib.parse.quote(value, safe="")

    def _path(self, path: str, query: dict[str, Any] | None = None) -> str:
        encoded = urllib.parse.quote(path, safe="/{}")
        if query:
            encoded += "?" + urllib.parse.urlencode(query)
        return encoded

    def _future_flag_url(self, environment_key: str, feature_id: int) -> str:
        parsed = urllib.parse.urlsplit(self.api_url)
        api_path = parsed.path.rstrip("/")
        prefix = api_path[: -len("/api/v1")] if api_path.endswith("/api/v1") else ""
        path = (
            f"{prefix}/api/__future__/environments/"
            f"{self._segment(environment_key)}/features/{feature_id}/"
        )
        return urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, path, "", ""))

    def _url(self, path: str) -> str:
        return urllib.parse.urljoin(self.api_url, path)

    def _same_api_origin(self, url: str) -> bool:
        base = urllib.parse.urlsplit(self.api_url)
        candidate = urllib.parse.urlsplit(url)
        return (
            candidate.scheme == base.scheme
            and candidate.netloc == base.netloc
            and candidate.path.startswith(base.path)
            and candidate.username is None
            and candidate.password is None
        )

    @staticmethod
    def _require_staging(binding: EnvironmentBinding) -> None:
        if binding.name.strip().casefold() != "staging":
            raise UnsupportedOperation(
                "Native experiment mutations are supported only in staging"
            )
