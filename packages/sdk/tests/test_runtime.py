import hashlib
import json
import urllib.request
import uuid
from pathlib import Path

import pytest

from heimdall import Client, ReleaseEnvelope
from heimdall.errors import ReleaseValidationError, RuntimeApiError, RuntimeResolutionError
from heimdall.models import canonical_manifest_bytes
from heimdall.transport import JsonHttpTransport, _SameOriginRedirectHandler

REPO_ROOT = Path(__file__).resolve().parents[3]
CONTROL_MANIFEST = json.loads((REPO_ROOT / "contracts/fixtures/release-control.json").read_text())
CONTROL_ID = "11111111-1111-4111-8111-111111111111"
TREATMENT_ID = "22222222-2222-4222-8222-222222222222"
EXPERIMENT_ID = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
NATIVE_EXPERIMENT_ID = 42
CONTROL_HASH = "2c62857ea6e8657e1037feaa7f858d1ff1c99f3ae22b53373e2f9d9046939b99"
EXPERIMENT = {
    "id": EXPERIMENT_ID,
    "flagsmith_experiment_id": str(NATIVE_EXPERIMENT_ID),
    "metric_key": "support_task_success",
    "variations": [
        {"key": "control", "release_id": CONTROL_ID},
        {"key": "treatment", "release_id": TREATMENT_ID},
    ],
}


class FakeTransport:
    def __init__(self, release=None, phase2_error_ids=(), descriptor_overrides=None):
        self.release = release or {
            "id": CONTROL_ID,
            "manifest": CONTROL_MANIFEST,
            "sha256": CONTROL_HASH,
        }
        self.phase2_error_ids = set(phase2_error_ids)
        self.descriptor_overrides = descriptor_overrides or {}
        self.calls = []

    def request(self, method, path, *, json_body=None, headers=None):
        self.calls.append((method, path, json_body, headers or {}))
        if path == "/runtime/resolve" and "evaluated_release_id" not in json_body:
            return {
                "agent_slug": "support-agent",
                "environment": "staging",
                "flag_name": "heimdall_support_agent_release",
                "stable_release_id": CONTROL_ID,
                "experiment": EXPERIMENT,
                **self.descriptor_overrides,
            }
        if path == "/runtime/resolve":
            release_id = json_body["evaluated_release_id"]
            if release_id in self.phase2_error_ids:
                raise RuntimeApiError("unknown release", status_code=404)
            release = {**self.release, "id": release_id}
            return {
                "agent_slug": "support-agent",
                "environment": "staging",
                "flag_name": "heimdall_support_agent_release",
                "stable_release_id": CONTROL_ID,
                "experiment": EXPERIMENT,
                "release": release,
                "assignment": {
                    "source": json_body["assignment_source"],
                    "release_id": release_id,
                    "variant_key": json_body.get("variant_key"),
                    "experiment_id": (
                        EXPERIMENT_ID if json_body["assignment_source"] == "experiment" else None
                    ),
                    "flagsmith_experiment_id": json_body.get("flagsmith_experiment_id"),
                },
                **self.descriptor_overrides,
            }
        if path.startswith("/runtime/releases/"):
            return self.release
        if path == "/runtime/runs":
            return {
                "id": "run-1",
                "client_run_id": json_body["client_run_id"],
                "status": "completed",
            }
        raise AssertionError(f"unexpected request: {method} {path}")


class FakeFlag:
    def __init__(
        self,
        value=CONTROL_ID,
        *,
        enrolled=True,
        variant="control",
        experiment_id=NATIVE_EXPERIMENT_ID,
    ):
        self.value = value
        self.enabled = True
        self.variant = variant
        self.experiment = type("Experiment", (), {"in_experiment": enrolled, "id": experiment_id})()


class FakeFlags:
    def __init__(self, flag):
        self.flag = flag

    def get_flag(self, name):
        assert name == "heimdall_support_agent_release"
        return self.flag

    def get_feature_value(self, name):
        assert name == "heimdall_support_agent_release"
        return self.flag.value


class FakeFlagsmith:
    def __init__(self, flag=None, error=None):
        self.flag = flag or FakeFlag()
        self.error = error
        self.identities = []
        self.exposures = []
        self.conversions = []
        self.flushes = 0

    def get_identity_flags(self, *, identifier):
        if self.error:
            raise self.error
        self.identities.append(identifier)
        return FakeFlags(self.flag)

    def track_exposure_event(self, **kwargs):
        self.exposures.append(kwargs)

    def track_event(self, *args, **kwargs):
        self.conversions.append((args, kwargs))

    def flush_events(self):
        self.flushes += 1


def test_manifest_digest_uses_shared_canonicalization_vector():
    raw = canonical_manifest_bytes(CONTROL_MANIFEST)
    assert raw == json.dumps(
        CONTROL_MANIFEST,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")
    assert hashlib.sha256(raw).hexdigest() == CONTROL_HASH


def test_release_rejects_a_bad_digest():
    with pytest.raises(ReleaseValidationError, match="digest"):
        ReleaseEnvelope.parse({"id": CONTROL_ID, "manifest": CONTROL_MANIFEST, "sha256": "0" * 64})


def test_manifest_rejects_unknown_fields_and_tools():
    unknown_field = {**CONTROL_MANIFEST, "mutable_alias": "latest"}
    unknown_tool = {**CONTROL_MANIFEST, "tools": ["run_shell"]}
    for manifest in (unknown_field, unknown_tool):
        with pytest.raises(ReleaseValidationError):
            ReleaseEnvelope.parse(
                {
                    "id": CONTROL_ID,
                    "manifest": manifest,
                    "sha256": hashlib.sha256(canonical_manifest_bytes(manifest)).hexdigest(),
                }
            )


def test_http_transport_scopes_bearer_and_idempotency_headers(monkeypatch):
    captured = {}

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return b'{"status":"completed"}'

    class FakeOpener:
        def open(self, request, *, timeout):
            captured["request"] = request
            captured["timeout"] = timeout
            return Response()

    def fake_build_opener(handler):
        captured["handler"] = handler
        return FakeOpener()

    monkeypatch.setattr("urllib.request.build_opener", fake_build_opener)
    transport = JsonHttpTransport("https://heimdall.test", "runtime-secret", timeout_seconds=2)

    result = transport.request(
        "POST",
        "/runtime/runs",
        json_body={"client_run_id": "run-123"},
        headers={"Idempotency-Key": "run-123"},
    )

    assert result == {"status": "completed"}
    request = captured["request"]
    assert request.full_url == "https://heimdall.test/api/v1/runtime/runs"
    assert request.get_header("Authorization") == "Bearer runtime-secret"
    assert request.get_header("Idempotency-key") == "run-123"
    assert captured["timeout"] == 2
    assert isinstance(captured["handler"], _SameOriginRedirectHandler)


def test_http_transport_rejects_cross_origin_redirect_without_following(monkeypatch):
    requests = []

    class RedirectingOpener:
        def __init__(self, handler):
            self.handler = handler

        def open(self, request, *, timeout):
            requests.append(request.full_url)
            return self.handler.redirect_request(
                request,
                None,
                302,
                "Found",
                {},
                "https://attacker.invalid/capture",
            )

    def fake_build_opener(handler):
        return RedirectingOpener(handler)

    monkeypatch.setattr("urllib.request.build_opener", fake_build_opener)
    transport = JsonHttpTransport("https://heimdall.test", "runtime-token")

    with pytest.raises(RuntimeApiError) as error:
        transport.request("POST", "/runtime/runs", json_body={"client_run_id": "run-1"})

    assert error.value.status_code == 302
    assert requests == ["https://heimdall.test/api/v1/runtime/runs"]


def test_http_transport_allows_same_origin_redirects():
    handler = _SameOriginRedirectHandler()
    request = urllib.request.Request(
        "https://heimdall.test/api/v1/runtime/resolve",
        headers={"Authorization": "Bearer test-token"},
        method="GET",
    )

    redirected = handler.redirect_request(
        request,
        None,
        302,
        "Found",
        {},
        "https://heimdall.test/api/v1/runtime/other",
    )

    assert redirected.full_url == "https://heimdall.test/api/v1/runtime/other"
    assert redirected.get_header("Authorization") == "Bearer test-token"


def test_transport_opener_uses_only_the_same_origin_redirect_handler():
    transport = JsonHttpTransport("https://heimdall.test", "runtime-token")
    redirect_handlers = [
        handler
        for handler in transport._opener.handlers
        if isinstance(handler, urllib.request.HTTPRedirectHandler)
    ]

    assert len(redirect_handlers) == 1
    assert type(redirect_handlers[0]) is _SameOriginRedirectHandler


@pytest.mark.parametrize(
    "base_url",
    [
        "http://heimdall.test/api/v1",
        "http://api:8002/api/v1",
        "ftp://heimdall.test/api/v1",
    ],
)
def test_client_rejects_non_tls_non_loopback_runtime_urls(base_url):
    with pytest.raises(ValueError):
        Client(base_url=base_url, runtime_token="runtime-token", transport=FakeTransport())


@pytest.mark.parametrize(
    "base_url",
    [
        "http://localhost:8002/api/v1",
        "http://127.0.0.1:8002/api/v1",
        "http://[::1]:8002/api/v1",
        "https://heimdall.test/api/v1",
    ],
)
def test_client_allows_loopback_http_and_remote_https(base_url):
    Client(base_url=base_url, runtime_token="runtime-token", transport=FakeTransport())


def test_client_allows_only_the_explicit_sandbox_http_origin():
    transport = JsonHttpTransport(
        "http://api:8002/api/v1",
        "runtime-token",
        sandbox_http_origin="http://api:8002",
    )
    assert transport.base_url == "http://api:8002/api/v1"

    Client(
        base_url="http://api:8002/api/v1",
        runtime_token="runtime-token",
        transport=FakeTransport(),
        sandbox_http_origin="http://api:8002",
    )

    with pytest.raises(ValueError):
        Client(
            base_url="http://api-dev:8002/api/v1",
            runtime_token="runtime-token",
            transport=FakeTransport(),
            sandbox_http_origin="http://api:8002",
        )

    with pytest.raises(ValueError):
        JsonHttpTransport("http://heimdall.test", "runtime-token")


def test_online_run_uses_same_identity_for_assignment_exposure_and_conversion():
    transport = FakeTransport()
    flagsmith = FakeFlagsmith(FakeFlag(value=TREATMENT_ID, variant="treatment"))
    client = Client(
        base_url="https://heimdall.test/api/v1",
        runtime_token="runtime-secret",
        flagsmith_api_url="http://flagsmith.test/api/v1/",
        flagsmith_environment_key="environment-secret",
        flagsmith_events_url="http://flagsmith.test/api/",
        transport=transport,
        flagsmith_client=flagsmith,
    )

    with client.run("support-agent", "staging", "synthetic-user-7") as run:
        assert run.release.id == uuid.UUID(TREATMENT_ID)
        assert run.config.model.name == "configured-model"
        assert run.assignment.source == "experiment"
        assert run.assignment.flag_value == TREATMENT_ID
        assert run.assignment.experiment_id == uuid.UUID(EXPERIMENT_ID)
        assert run.assignment.flagsmith_experiment_id == NATIVE_EXPERIMENT_ID
        assert type(run.assignment.flagsmith_experiment_id) is int
        run.finish(success=True, input_tokens=12, output_tokens=3)

    assert flagsmith.identities == ["synthetic-user-7"]
    assert flagsmith.exposures == [
        {
            "feature_name": "heimdall_support_agent_release",
            "identifier": "synthetic-user-7",
            "value": "treatment",
            "metadata": {"experiment_id": NATIVE_EXPERIMENT_ID},
        }
    ]
    assert flagsmith.conversions == [
        (("support_task_success",), {"identifier": "synthetic-user-7"})
    ]
    assert flagsmith.flushes == 1

    phase_one = next(call for call in transport.calls if call[1] == "/runtime/resolve")
    phase_two = [call for call in transport.calls if call[1] == "/runtime/resolve"][-1]
    assert phase_one[2] == {"agent_slug": "support-agent", "environment": "staging"}
    assert phase_two[2]["evaluated_release_id"] == TREATMENT_ID
    assert phase_two[2]["assignment_source"] == "experiment"
    assert phase_two[2]["variant_key"] == "treatment"
    assert phase_two[2]["flagsmith_experiment_id"] == NATIVE_EXPERIMENT_ID
    run_post = next(call for call in transport.calls if call[1] == "/runtime/runs")
    assert run_post[3]["Idempotency-Key"] == str(run.client_run_id)
    assert run_post[2]["identity_hash"] == hashlib.sha256(b"synthetic-user-7").hexdigest()
    assert run_post[2]["assignment"]["flagsmith_experiment_id"] == NATIVE_EXPERIMENT_ID
    assert "synthetic-user-7" not in json.dumps(run_post[2])


def test_offline_run_uses_explicit_release_without_flagsmith_events():
    transport = FakeTransport()
    flagsmith = FakeFlagsmith()
    client = Client(
        base_url="https://heimdall.test/api/v1",
        runtime_token="runtime-secret",
        transport=transport,
        flagsmith_client=flagsmith,
    )

    with client.run(
        "support-agent", "staging", "offline-user", mode="offline", release_id=CONTROL_ID
    ) as run:
        assert run.assignment.source == "offline"
        run.finish(success=False)

    assert flagsmith.identities == []
    assert flagsmith.exposures == []
    assert flagsmith.conversions == []
    assert not any(call[1] == "/runtime/resolve" for call in transport.calls)
    run_post = next(call for call in transport.calls if call[1] == "/runtime/runs")
    assert run_post[2]["mode"] == "offline"
    assert run_post[2]["success"] is False


def test_preview_has_no_native_events_or_run_ingest():
    transport = FakeTransport()
    flagsmith = FakeFlagsmith()
    client = Client(
        base_url="https://heimdall.test/api/v1",
        runtime_token="runtime-secret",
        transport=transport,
        flagsmith_client=flagsmith,
    )

    with client.run(
        "support-agent", "staging", "preview-user", mode="preview", release_id=CONTROL_ID
    ) as run:
        assert run.config.agent_slug == "support-agent"

    assert flagsmith.identities == []
    assert not any(call[1] == "/runtime/runs" for call in transport.calls)


def test_invalid_online_release_uses_only_explicit_stable_fallback_without_exposure():
    transport = FakeTransport(phase2_error_ids={TREATMENT_ID})
    flagsmith = FakeFlagsmith(FakeFlag(value=TREATMENT_ID, variant="treatment"))
    fallback = {"id": CONTROL_ID, "manifest": CONTROL_MANIFEST, "sha256": CONTROL_HASH}
    client = Client(
        base_url="https://heimdall.test/api/v1",
        runtime_token="runtime-secret",
        transport=transport,
        flagsmith_client=flagsmith,
        fallback_release=fallback,
    )

    with client.run("support-agent", "staging", "synthetic-user-8") as run:
        assert run.assignment.source == "fallback"
        assert run.release.id == uuid.UUID(CONTROL_ID)
        run.finish(success=True)

    assert flagsmith.exposures == []
    assert flagsmith.conversions == []
    phase_two_bodies = [
        call[2] for call in transport.calls if call[1] == "/runtime/resolve" and call[2]
    ][1:]
    assert phase_two_bodies[0]["assignment_source"] == "experiment"
    assert phase_two_bodies[1]["assignment_source"] == "fallback"
    assert phase_two_bodies[1]["evaluated_release_id"] == CONTROL_ID


def test_unknown_release_fails_closed_without_explicit_fallback():
    transport = FakeTransport()
    flagsmith = FakeFlagsmith(FakeFlag(value=TREATMENT_ID, variant="control"))
    client = Client(
        base_url="https://heimdall.test/api/v1",
        runtime_token="runtime-secret",
        transport=transport,
        flagsmith_client=flagsmith,
    )

    with (
        pytest.raises(RuntimeResolutionError),
        client.run("support-agent", "staging", "synthetic-user-9"),
    ):
        pytest.fail("unknown release must not reach agent code")

    assert flagsmith.exposures == []


def test_flagsmith_unavailable_uses_configured_stable_fallback_without_native_events():
    transport = FakeTransport()
    flagsmith = FakeFlagsmith(error=TimeoutError("offline"))
    fallback = {"id": CONTROL_ID, "manifest": CONTROL_MANIFEST, "sha256": CONTROL_HASH}
    client = Client(
        base_url="https://heimdall.test/api/v1",
        runtime_token="runtime-secret",
        transport=transport,
        flagsmith_client=flagsmith,
        fallback_release=fallback,
    )

    with client.run("support-agent", "staging", "synthetic-user-12") as run:
        assert run.assignment.source == "fallback"
        run.finish(success=True)

    assert flagsmith.exposures == []
    assert flagsmith.conversions == []
    assert flagsmith.flushes == 0


def test_scored_failure_is_exposed_but_never_converted():
    transport = FakeTransport()
    flagsmith = FakeFlagsmith(FakeFlag(value=TREATMENT_ID, variant="treatment"))
    client = Client(
        base_url="https://heimdall.test/api/v1",
        runtime_token="runtime-secret",
        transport=transport,
        flagsmith_client=flagsmith,
    )

    with client.run("support-agent", "staging", "synthetic-user-14") as run:
        run.finish(success=False)

    assert len(flagsmith.exposures) == 1
    assert flagsmith.conversions == []
    assert run.native_events.exposure_attempted == 1
    assert run.native_events.conversion_attempted == 0


def test_scope_mismatch_does_not_use_local_fallback():
    transport = FakeTransport(descriptor_overrides={"environment": "other"})
    flagsmith = FakeFlagsmith()
    fallback = {"id": CONTROL_ID, "manifest": CONTROL_MANIFEST, "sha256": CONTROL_HASH}
    client = Client(
        base_url="https://heimdall.test/api/v1",
        runtime_token="runtime-secret",
        transport=transport,
        flagsmith_client=flagsmith,
        fallback_release=fallback,
    )

    with (
        pytest.raises(RuntimeResolutionError),
        client.run("support-agent", "staging", "synthetic-user-15"),
    ):
        pytest.fail("scope mismatch must not reach agent code")

    assert flagsmith.identities == []


def test_worker_sink_supplies_stable_id_and_skips_runtime_post():
    transport = FakeTransport()
    flagsmith = FakeFlagsmith(FakeFlag(enrolled=False, variant=None))
    seen = []
    client_run_id = uuid.uuid5(uuid.NAMESPACE_URL, "job/task/control")
    client = Client(
        base_url="https://heimdall.test/api/v1",
        runtime_token="runtime-secret",
        transport=transport,
        flagsmith_client=flagsmith,
    )

    with client.run(
        "support-agent",
        "staging",
        "synthetic-user-10",
        client_run_id=client_run_id,
        telemetry_sink=seen.append,
    ) as run:
        assert run.client_run_id == client_run_id
        run.record_tool(
            "lookup_order",
            4,
            "success",
            {"order_id": "O-001", "api_token": "must-not-leak"},
        )
        run.finish(success=False)

    assert len(seen) == 1
    assert seen[0]["client_run_id"] == str(client_run_id)
    assert seen[0]["trace_events"][0]["type"] == "tool_completed"
    assert seen[0]["trace_events"][0]["payload"]["metadata"]["api_token"] == "[redacted]"
    assert flagsmith.exposures == []
    assert flagsmith.conversions == []
    assert not any(call[1] == "/runtime/runs" for call in transport.calls)


def test_worker_sink_receives_native_attempts_after_flush_without_delivery_claim():
    transport = FakeTransport()
    flagsmith = FakeFlagsmith(FakeFlag(value=TREATMENT_ID, variant="treatment"))
    seen = []
    client = Client(
        base_url="https://heimdall.test/api/v1",
        runtime_token="runtime-secret",
        transport=transport,
        flagsmith_client=flagsmith,
    )

    with client.run(
        "support-agent", "staging", "synthetic-user-13", telemetry_sink=seen.append
    ) as run:
        run.finish(success=True)

    assert seen[0]["native_events"] == {
        "exposure_attempted": 1,
        "conversion_attempted": 1,
        "flush_requested": True,
        "delivery_acknowledged": None,
        "enqueue_error": None,
        "flush_error": None,
    }
    assert flagsmith.flushes == 1
    assert not any(call[1] == "/runtime/runs" for call in transport.calls)


@pytest.mark.parametrize(
    "flag",
    [
        FakeFlag(value=TREATMENT_ID, variant="control"),
        FakeFlag(value=CONTROL_ID, variant="treatment"),
        FakeFlag(value=TREATMENT_ID, variant="treatment", experiment_id=7),
    ],
)
def test_mismatched_native_experiment_or_variant_never_records_exposure(flag):
    transport = FakeTransport()
    flagsmith = FakeFlagsmith(flag)
    fallback = {"id": CONTROL_ID, "manifest": CONTROL_MANIFEST, "sha256": CONTROL_HASH}
    client = Client(
        base_url="https://heimdall.test/api/v1",
        runtime_token="runtime-secret",
        transport=transport,
        flagsmith_client=flagsmith,
        fallback_release=fallback,
    )

    with client.run("support-agent", "staging", "synthetic-user-11") as run:
        assert run.assignment.source == "fallback"
        run.finish(success=True)

    assert flagsmith.exposures == []
    assert flagsmith.conversions == []
