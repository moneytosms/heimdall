import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    database_url: str
    operator_token: str | None
    flagsmith_api_url: str
    flagsmith_management_token_ref: str | None
    allowed_model_profiles: frozenset[str]
    allowed_tools: frozenset[str]
    flagsmith_management_auth_scheme: str = "Api-Key"
    benchmark_enabled: bool = False
    gemini_api_key: str | None = None
    gemini_model: str | None = None
    benchmark_runtime_token: str | None = None
    benchmark_flagsmith_staging_env_key: str | None = None
    runtime_api_url: str = "http://api:8002/api/v1"
    flagsmith_events_url: str = "http://flagsmith:8000/api/"
    cpa_base_url: str | None = None
    cpa_api_key: str | None = None
    cpa_model: str | None = None

    def __post_init__(self) -> None:
        if self.flagsmith_management_auth_scheme not in {"Api-Key", "Token"}:
            raise ValueError("Unsupported Flagsmith management auth scheme")

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            database_url=os.environ.get("HEIMDALL_DATABASE_URL", "sqlite:///./heimdall.db"),
            operator_token=os.environ.get("HEIMDALL_OPERATOR_TOKEN"),
            flagsmith_api_url=os.environ.get(
                "HEIMDALL_FLAGSMITH_API_URL", "http://flagsmith:8000/api/v1/"
            ),
            flagsmith_management_token_ref=os.environ.get(
                "HEIMDALL_FLAGSMITH_MANAGEMENT_TOKEN_REF"
            ),
            flagsmith_management_auth_scheme=os.environ.get(
                "HEIMDALL_FLAGSMITH_MANAGEMENT_AUTH_SCHEME", "Api-Key"
            ),
            benchmark_enabled=os.environ.get("HEIMDALL_BENCHMARK_ENABLED", "false").lower()
            == "true",
            gemini_api_key=os.environ.get("GEMINI_API_KEY"),
            gemini_model=os.environ.get("GEMINI_MODEL"),
            benchmark_runtime_token=os.environ.get("HEIMDALL_BENCHMARK_RUNTIME_TOKEN"),
            benchmark_flagsmith_staging_env_key=os.environ.get("FLAGSMITH_STAGING_ENV_KEY"),
            runtime_api_url=os.environ.get("HEIMDALL_RUNTIME_API_URL", "http://api:8002/api/v1"),
            flagsmith_events_url=os.environ.get(
                "HEIMDALL_FLAGSMITH_EVENTS_URL", "http://flagsmith:8000/api/"
            ),
            cpa_base_url=os.environ.get("CPA_BASE_URL"),
            cpa_api_key=os.environ.get("CPA_API_KEY"),
            cpa_model=os.environ.get("CPA_MODEL"),
            allowed_model_profiles=frozenset(
                part.strip()
                for part in os.environ.get("HEIMDALL_ALLOWED_MODEL_PROFILES", "default").split(",")
                if part.strip()
            ),
            allowed_tools=frozenset(
                part.strip()
                for part in os.environ.get(
                    "HEIMDALL_ALLOWED_TOOLS", "lookup_order,lookup_policy"
                ).split(",")
                if part.strip()
            ),
        )
