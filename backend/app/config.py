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
