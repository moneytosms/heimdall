from __future__ import annotations

import ipaddress
import json
import urllib.error
import urllib.request
from typing import Any, Protocol
from urllib.parse import urlsplit

from heimdall.errors import RuntimeApiError


class RuntimeTransport(Protocol):
    def request(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> Any: ...


def _url_origin(url: str) -> tuple[str, str, int]:
    if not isinstance(url, str) or not url or url != url.strip():
        raise ValueError("runtime URL is invalid")
    try:
        parsed = urlsplit(url)
        scheme = parsed.scheme.lower()
        hostname = parsed.hostname
        port = parsed.port
    except ValueError as exc:
        raise ValueError("runtime URL is invalid") from exc
    if scheme not in {"http", "https"} or not hostname:
        raise ValueError("runtime URL must use HTTP or HTTPS and include a hostname")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("runtime URL must not include credentials")
    try:
        address = ipaddress.ip_address(hostname)
        hostname = address.compressed.lower()
    except ValueError:
        if "%" in hostname:
            raise ValueError("runtime URL hostname is invalid") from None
        try:
            hostname = hostname.rstrip(".").encode("idna").decode("ascii").lower()
        except UnicodeError as exc:
            raise ValueError("runtime URL hostname is invalid") from exc
        if not hostname:
            raise ValueError("runtime URL hostname is invalid")
    if port is not None and not 1 <= port <= 65535:
        raise ValueError("runtime URL port is invalid")
    return scheme, hostname, port or (443 if scheme == "https" else 80)


def validate_runtime_base_url(base_url: str, sandbox_http_origin: str | None = None) -> None:
    if not isinstance(base_url, str) or not base_url:
        raise ValueError("runtime base URL is required")
    try:
        parsed = urlsplit(base_url)
    except (TypeError, ValueError) as exc:
        raise ValueError("runtime base URL is invalid") from exc
    if parsed.query or parsed.fragment or "?" in base_url or "#" in base_url:
        raise ValueError("runtime base URL must not include a query or fragment")
    origin = _url_origin(base_url)
    if sandbox_http_origin is not None:
        if not isinstance(sandbox_http_origin, str) or not sandbox_http_origin:
            raise ValueError("sandbox HTTP origin is invalid")
        try:
            allowed = urlsplit(sandbox_http_origin)
        except (TypeError, ValueError) as exc:
            raise ValueError("sandbox HTTP origin is invalid") from exc
        if (
            allowed.path not in {"", "/"}
            or allowed.query
            or allowed.fragment
            or "?" in sandbox_http_origin
            or "#" in sandbox_http_origin
        ):
            raise ValueError("sandbox HTTP origin must contain only an origin")
        allowed_origin = _url_origin(sandbox_http_origin)
        if allowed_origin[0] != "http":
            raise ValueError("sandbox HTTP origin must use HTTP")
    else:
        allowed_origin = None

    hostname = origin[1]
    try:
        address = ipaddress.ip_address(hostname)
        is_loopback = address.is_loopback or (
            address.ipv4_mapped is not None and address.ipv4_mapped.is_loopback
        )
    except ValueError:
        is_loopback = hostname == "localhost" or hostname.endswith(".localhost")

    if origin[0] == "https" or is_loopback:
        return
    if origin[0] == "http" and origin == allowed_origin:
        return
    raise ValueError(
        "runtime base URL must use HTTPS, loopback HTTP, or the configured sandbox origin"
    )


class _SameOriginRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        try:
            same_origin = _url_origin(req.full_url) == _url_origin(newurl)
        except ValueError:
            same_origin = False
        if not same_origin:
            raise urllib.error.HTTPError(req.full_url, code, msg, headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class JsonHttpTransport:
    def __init__(
        self,
        base_url: str,
        runtime_token: str,
        timeout_seconds: float = 5,
        *,
        sandbox_http_origin: str | None = None,
    ):
        validate_runtime_base_url(base_url, sandbox_http_origin)
        self.base_url = base_url.rstrip("/")
        if not self.base_url.endswith("/api/v1"):
            self.base_url += "/api/v1"
        self.runtime_token = runtime_token
        self.timeout_seconds = timeout_seconds
        self._opener = urllib.request.build_opener(_SameOriginRedirectHandler())

    def request(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> Any:
        request_headers = {
            "Authorization": f"Bearer {self.runtime_token}",
            "Accept": "application/json",
        }
        if json_body is not None:
            request_headers["Content-Type"] = "application/json"
        if headers:
            request_headers.update(headers)
        try:
            body = (
                json.dumps(
                    json_body, separators=(",", ":"), ensure_ascii=False, allow_nan=False
                ).encode("utf-8")
                if json_body is not None
                else None
            )
            request = urllib.request.Request(
                self.base_url + path,
                data=body,
                headers=request_headers,
                method=method,
            )
            with self._opener.open(request, timeout=self.timeout_seconds) as response:
                payload = response.read()
        except urllib.error.HTTPError as exc:
            raise RuntimeApiError(
                f"runtime API returned HTTP {exc.code}", status_code=exc.code
            ) from None
        except (urllib.error.URLError, TimeoutError, OSError, ValueError):
            raise RuntimeApiError("runtime API request failed") from None
        if not payload:
            return None
        try:
            return json.loads(payload)
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise RuntimeApiError("runtime API returned invalid JSON") from None
