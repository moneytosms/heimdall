from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from heimdall.errors import ConfigurationError, FlagsmithError


@dataclass(frozen=True)
class FlagEvaluation:
    value: str
    enabled: bool
    enrolled: bool
    variant_key: str | None
    experiment_id: Any | None


class FlagsmithAdapter:
    def __init__(self, client: Any):
        self.client = client

    @classmethod
    def create(
        cls,
        *,
        environment_key: str | None,
        api_url: str | None,
        events_url: str | None,
    ) -> FlagsmithAdapter:
        if not environment_key:
            raise ConfigurationError("Flagsmith environment key is required for online runs")
        try:
            from flagsmith import EventProcessorConfig, Flagsmith
        except ImportError as exc:
            raise ConfigurationError("flagsmith==6.7.0 is required for online runs") from exc

        options: dict[str, Any] = {
            "environment_key": environment_key,
            "enable_events": True,
        }
        if api_url:
            options["api_url"] = api_url
        if events_url:
            options["event_processor_config"] = EventProcessorConfig(events_api_url=events_url)
        try:
            return cls(Flagsmith(**options))
        except Exception as exc:
            raise FlagsmithError("Flagsmith client initialization failed") from exc

    def evaluate(self, identity: str, flag_name: str) -> FlagEvaluation:
        try:
            flags = self.client.get_identity_flags(identifier=identity)
            flag = flags.get_flag(flag_name)
            value = flags.get_feature_value(flag_name)
        except Exception as exc:
            raise FlagsmithError("Flagsmith identity evaluation failed") from exc

        if not isinstance(value, str) or not value:
            raise FlagsmithError("Flagsmith returned no release flag value")

        experiment = getattr(flag, "experiment", None)
        enrolled = bool(experiment and getattr(experiment, "in_experiment", False))
        variant = getattr(flag, "variant", None)
        if variant is not None and not isinstance(variant, str):
            raise FlagsmithError("Flagsmith returned an invalid experiment variant")
        return FlagEvaluation(
            value=value,
            enabled=bool(getattr(flag, "enabled", False)),
            enrolled=enrolled,
            variant_key=variant,
            experiment_id=getattr(experiment, "id", None) if enrolled else None,
        )

    def record_exposure(
        self,
        *,
        flag_name: str,
        identity: str,
        variant_key: str,
        experiment_id: Any,
    ) -> None:
        try:
            self.client.track_exposure_event(
                feature_name=flag_name,
                identifier=identity,
                value=variant_key,
                metadata={"experiment_id": experiment_id},
            )
        except Exception as exc:
            raise FlagsmithError("Flagsmith exposure enqueue failed") from exc

    def record_conversion(self, *, event_name: str, identity: str) -> None:
        try:
            self.client.track_event(event_name, identifier=identity)
        except Exception as exc:
            raise FlagsmithError("Flagsmith conversion enqueue failed") from exc

    def flush(self) -> None:
        try:
            self.client.flush_events()
        except Exception as exc:
            raise FlagsmithError("Flagsmith event flush failed") from exc
