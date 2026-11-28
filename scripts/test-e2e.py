#!/usr/bin/env python3
"""Exercise Heimdall against an explicitly opted-in disposable loopback stack."""

from __future__ import annotations

import argparse
import copy
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping
from uuid import uuid4


PROJECT = "heimdall-e2e"
API_URL = "http://127.0.0.1:8320"
WEB_URL = "http://127.0.0.1:3320"
FIXTURE_BANNER = "Contract fixtures only. Live reads and mutations are disabled."
MAX_RESPONSE_BYTES = 5_000_000


class CheckFailure(RuntimeError):
    pass


@dataclass(frozen=True)
class Config:
    api_url: str
    web_url: str
    operator_token: str


@dataclass(frozen=True)
class HttpResult:
    status: int
    headers: Mapping[str, str]
    body: bytes


class NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


HTTP = urllib.request.build_opener(
    urllib.request.ProxyHandler({}), NoRedirectHandler()
)


def require(condition: bool, message: str) -> None:
    if not condition:
        raise CheckFailure(message)


def validate_config(env: Mapping[str, str]) -> Config:
    require(
        env.get("HEIMDALL_E2E_DISPOSABLE") == PROJECT,
        f"refusing: set HEIMDALL_E2E_DISPOSABLE={PROJECT} to opt into disposable writes",
    )
    require(
        env.get("HEIMDALL_COMPOSE_PROJECT") == PROJECT,
        f"refusing: HEIMDALL_COMPOSE_PROJECT must be {PROJECT}",
    )
    require(env.get("HEIMDALL_API_URL") == API_URL, f"refusing: API URL must be {API_URL}")
    require(env.get("HEIMDALL_WEB_URL") == WEB_URL, f"refusing: web URL must be {WEB_URL}")
    token = env.get("HEIMDALL_OPERATOR_TOKEN", "")
    require(bool(token), "refusing: HEIMDALL_OPERATOR_TOKEN is required (value is never printed)")
    return Config(API_URL, WEB_URL, token)


def request(
    base_url: str,
    path: str,
    *,
    method: str = "GET",
    token: str | None = None,
    payload: object | None = None,
    idempotency_key: str | None = None,
    label: str,
) -> HttpResult:
    require(path.startswith("/") and not path.startswith("//"), "invalid internal request path")
    headers = {"Accept": "application/json, text/html", "User-Agent": "heimdall-e2e/1"}
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    if idempotency_key is not None:
        headers["Idempotency-Key"] = idempotency_key
    data = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")
    req = urllib.request.Request(base_url + path, data=data, headers=headers, method=method)
    try:
        with HTTP.open(req, timeout=8) as response:
            status = response.status
            response_headers = {key.lower(): value for key, value in response.headers.items()}
            body = response.read(MAX_RESPONSE_BYTES + 1)
    except urllib.error.HTTPError as error:
        status = error.code
        response_headers = (
            {key.lower(): value for key, value in error.headers.items()} if error.headers else {}
        )
        body = error.read(MAX_RESPONSE_BYTES + 1)
    except (urllib.error.URLError, TimeoutError, OSError):
        raise CheckFailure(f"{label}: request failed; no retry was attempted") from None
    require(len(body) <= MAX_RESPONSE_BYTES, f"{label}: response exceeded the size limit")
    return HttpResult(status, response_headers, body)


def expect_status(result: HttpResult, expected: int, label: str) -> None:
    require(result.status == expected, f"{label}: HTTP {result.status}, expected {expected}")


def expect_json(result: HttpResult, expected: int, label: str) -> dict:
    expect_status(result, expected, label)
    try:
        value = json.loads(result.body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise CheckFailure(f"{label}: response was not JSON") from None
    require(isinstance(value, dict), f"{label}: expected a JSON object")
    return value


def load_fixture(root: Path, filename: str) -> dict:
    path = root / "contracts" / "fixtures" / filename
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        raise CheckFailure(f"required contract fixture is unavailable: contracts/fixtures/{filename}") from None
    require(isinstance(value, dict), f"contract fixture is not a JSON object: {filename}")
    return value


def prepare_payloads(agent_fixture: dict, control_fixture: dict, treatment_fixture: dict, suffix: str):
    slug = f"e2e-{suffix}"
    agent = {
        key: copy.deepcopy(agent_fixture[key])
        for key in ("slug", "name", "description", "supported_capabilities")
        if key in agent_fixture
    }
    agent["slug"] = slug
    agent["name"] = f"Heimdall E2E {suffix}"
    agent["description"] = "Synthetic disposable E2E record"
    require("supported_capabilities" in agent, "agent fixture lacks supported_capabilities")

    control = copy.deepcopy(control_fixture)
    treatment = copy.deepcopy(treatment_fixture)
    control["agent_slug"] = slug
    treatment["agent_slug"] = slug
    require(control != treatment, "control and treatment fixtures must differ")
    return slug, agent, control, treatment


def json_body(result: HttpResult, label: str) -> dict:
    try:
        value = json.loads(result.body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise CheckFailure(f"{label}: response was not JSON") from None
    require(isinstance(value, dict), f"{label}: expected a JSON object")
    return value


def check_health(config: Config) -> None:
    live = expect_json(request(config.api_url, "/health/live", label="API liveness"), 200, "API liveness")
    require(live.get("status") == "ok", "API liveness did not report ok")
    print("PASS API liveness")

    ready = expect_json(request(config.api_url, "/health/ready", label="API readiness"), 200, "API readiness")
    require(ready.get("status") == "ok" and ready.get("database") == "ready", "API database is not ready")
    require(bool(ready.get("migration")), "API did not report an applied migration")
    print("PASS API readiness and migration")

    proxy = request(config.web_url, "/api/health/ready", label="web API health proxy")
    expect_status(proxy, 200, "web API health proxy")
    print("PASS web API health proxy")

    page = request(config.web_url, "/", label="web home")
    expect_status(page, 200, "web home")
    content_type = page.headers.get("content-type", "")
    require("text/html" in content_type.lower(), "web home did not return HTML")
    html = page.body.decode("utf-8", errors="replace")
    require(FIXTURE_BANNER not in html, "web home opened fixture preview by default")
    preview = request(config.web_url, "/?preview=fixtures", label="web fixture preview")
    expect_status(preview, 200, "web fixture preview")
    preview_html = preview.body.decode("utf-8", errors="replace")
    require(FIXTURE_BANNER in preview_html, "web fixture mode was not observable in the preview response")
    print("PASS web home is live mode; fixture preview is explicit")


def check_api_guards(config: Config, suffix: str) -> None:
    unauthorized = request(
        config.api_url,
        "/api/v1/agents?limit=1",
        label="operator auth guard",
    )
    expect_status(unauthorized, 401, "operator auth guard")
    print("PASS API rejects unauthenticated operator reads")

    missing_manifest = request(
        config.api_url,
        f"/api/v1/agents/{uuid4()}/releases",
        method="POST",
        token=config.operator_token,
        payload={},
        idempotency_key=f"e2e-{suffix}-invalid-manifest",
        label="release validation guard",
    )
    expect_status(missing_manifest, 422, "release validation guard")
    print("PASS API rejects invalid release manifest without creating a record")


def check_openapi_immutability(config: Config) -> None:
    result = request(config.api_url, "/openapi.json", label="OpenAPI read")
    if result.status != 200:
        print("SKIP OpenAPI release-method check (schema endpoint is unavailable)")
        return
    spec = json_body(result, "OpenAPI read")
    paths = spec.get("paths", {})
    release_path = paths.get("/api/v1/releases/{release_id}") if isinstance(paths, dict) else None
    if not isinstance(release_path, dict):
        print("SKIP OpenAPI release-method check (release path is not published)")
        return
    methods = {method.lower() for method in release_path}
    require(not methods.intersection({"patch", "put", "delete"}), "release API exposes a mutating method")
    print("PASS OpenAPI exposes no release update or delete method")


def create_agent(config: Config, payload: dict, suffix: str) -> dict:
    result = request(
        config.api_url,
        "/api/v1/agents",
        method="POST",
        token=config.operator_token,
        payload=payload,
        idempotency_key=f"e2e-{suffix}-agent",
        label="create synthetic agent",
    )
    agent = expect_json(result, 201, "create synthetic agent")
    require(agent.get("slug") == payload["slug"], "created agent slug did not match")
    require(bool(agent.get("id")), "created agent did not return an id")
    print("PASS created one uniquely named synthetic agent")
    return agent


def create_release(config: Config, agent_id: str, manifest: dict, suffix: str, role: str) -> dict:
    result = request(
        config.api_url,
        f"/api/v1/agents/{agent_id}/releases",
        method="POST",
        token=config.operator_token,
        payload=manifest,
        idempotency_key=f"e2e-{suffix}-{role}",
        label=f"create {role} release",
    )
    release = expect_json(result, 201, f"create {role} release")
    require(bool(release.get("id")), f"{role} release did not return an id")
    require(release.get("agent_id") == agent_id, f"{role} release is not scoped to the synthetic agent")
    require(release.get("manifest") == manifest, f"{role} release manifest changed on persistence")
    require(bool(re.fullmatch(r"[0-9a-f]{64}", str(release.get("sha256", "")))), f"{role} release digest is invalid")
    require(isinstance(release.get("version"), int), f"{role} release version is invalid")
    print(f"PASS created immutable {role} release")
    return release


def verify_readback(config: Config, agent: dict, control: dict, treatment: dict) -> None:
    agent_id = agent["id"]
    agent_read = expect_json(
        request(config.api_url, f"/api/v1/agents/{agent_id}", token=config.operator_token, label="agent readback"),
        200,
        "agent readback",
    )
    require(agent_read.get("slug") == agent["slug"], "agent readback did not match")

    for release in (control, treatment):
        release_id = release["id"]
        readback = expect_json(
            request(config.api_url, f"/api/v1/releases/{release_id}", token=config.operator_token, label="release readback"),
            200,
            "release readback",
        )
        require(readback == release, "release readback did not match its create response")

    listing = expect_json(
        request(
            config.api_url,
            f"/api/v1/agents/{agent_id}/releases?limit=10",
            token=config.operator_token,
            label="release list readback",
        ),
        200,
        "release list readback",
    )
    items = listing.get("items")
    require(isinstance(items, list), "release list did not return items")
    listed_ids = {item.get("id") for item in items if isinstance(item, dict)}
    expected_ids = {control["id"], treatment["id"]}
    require(listed_ids == expected_ids, "synthetic agent does not have exactly the two expected releases")

    query = urllib.parse.urlencode({"against": control["id"]})
    diff = expect_json(
        request(
            config.api_url,
            f"/api/v1/releases/{treatment['id']}/diff?{query}",
            token=config.operator_token,
            label="release diff",
        ),
        200,
        "release diff",
    )
    require(diff.get("release_id") == treatment["id"], "diff returned the wrong treatment release")
    require(diff.get("against_release_id") == control["id"], "diff returned the wrong control release")
    require(isinstance(diff.get("changes"), list) and bool(diff["changes"]), "release diff is empty")
    print("PASS agent and two release readbacks; structured diff is non-empty")


def run_e2e(config: Config) -> None:
    root = Path(__file__).resolve().parents[1]
    suffix = uuid4().hex[:16]
    agent_fixture = load_fixture(root, "agent-response.json")
    control_fixture = load_fixture(root, "release-control.json")
    treatment_fixture = load_fixture(root, "release-treatment.json")
    slug, agent_payload, control_manifest, treatment_manifest = prepare_payloads(
        agent_fixture, control_fixture, treatment_fixture, suffix
    )

    check_health(config)
    check_api_guards(config, suffix)
    check_openapi_immutability(config)
    agent = create_agent(config, agent_payload, suffix)
    control = create_release(config, agent["id"], control_manifest, suffix, "control")
    treatment = create_release(config, agent["id"], treatment_manifest, suffix, "treatment")
    require(control["id"] != treatment["id"], "control and treatment release IDs must differ")
    verify_readback(config, agent, control, treatment)
    print(f"PASS disposable Heimdall API/web E2E for {slug}")
    print("No Flagsmith state, SDK events, or model APIs were touched; synthetic records are retained.")


def run_self_test() -> None:
    base = {
        "HEIMDALL_E2E_DISPOSABLE": PROJECT,
        "HEIMDALL_COMPOSE_PROJECT": PROJECT,
        "HEIMDALL_API_URL": API_URL,
        "HEIMDALL_WEB_URL": WEB_URL,
        "HEIMDALL_OPERATOR_TOKEN": "test-token-not-used-for-network",
    }
    config = validate_config(base)
    require(config.operator_token == base["HEIMDALL_OPERATOR_TOKEN"], "self-test config mismatch")

    for key, value in (
        ("HEIMDALL_E2E_DISPOSABLE", ""),
        ("HEIMDALL_COMPOSE_PROJECT", "heimdall-dayzero"),
        ("HEIMDALL_API_URL", "http://example.com:8320"),
        ("HEIMDALL_WEB_URL", "http://127.0.0.1:3000"),
        ("HEIMDALL_OPERATOR_TOKEN", ""),
    ):
        invalid = dict(base)
        invalid[key] = value
        try:
            validate_config(invalid)
        except CheckFailure:
            continue
        raise CheckFailure(f"self-test did not reject unsafe config field {key}")

    original_agent = {
        "slug": "fixture",
        "name": "Fixture",
        "description": "Fixture description",
        "supported_capabilities": ["lookup_order"],
        "id": "ignored-server-field",
    }
    control = {"agent_slug": "fixture", "skills": []}
    treatment = {"agent_slug": "fixture", "skills": [{"name": "skill", "content": "synthetic"}]}
    slug, agent, prepared_control, prepared_treatment = prepare_payloads(original_agent, control, treatment, "abc123")
    require(slug == "e2e-abc123" and agent["slug"] == slug, "self-test agent payload mismatch")
    require("id" not in agent, "self-test included server-owned agent fields")
    require(prepared_control["agent_slug"] == slug and prepared_treatment["agent_slug"] == slug, "self-test release scope mismatch")
    require(control["agent_slug"] == "fixture" and original_agent["slug"] == "fixture", "self-test mutated shared fixtures")
    print("PASS safe config and payload self-tests (no network)")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="test the fail-closed gate and payload preparation without network or credentials",
    )
    args = parser.parse_args(argv)
    try:
        if args.self_test:
            run_self_test()
        else:
            run_e2e(validate_config(os.environ))
    except CheckFailure as error:
        print(f"FAIL {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
