from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any, Protocol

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


class JsonHttpTransport:
    def __init__(self, base_url: str, runtime_token: str, timeout_seconds: float = 5):
        self.base_url = base_url.rstrip("/")
        if not self.base_url.endswith("/api/v1"):
            self.base_url += "/api/v1"
        self.runtime_token = runtime_token
        self.timeout_seconds = timeout_seconds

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
            with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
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
