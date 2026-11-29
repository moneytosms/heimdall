import os
from dataclasses import dataclass
from typing import Any, Protocol
from uuid import UUID


@dataclass(frozen=True)
class EnvironmentBinding:
    id: UUID
    agent_slug: str
    name: str
    flagsmith_project_id: str | None
    environment_key_ref: str | None
    flag_name: str
    stable_release_id: UUID | None


class FlagsmithError(RuntimeError):
    pass


class FlagsmithUnavailable(FlagsmithError):
    pass


class UnsupportedOperation(FlagsmithError):
    pass


class ManagementSecretResolver(Protocol):
    def resolve(self, reference: str) -> str: ...


class EnvironmentSecretResolver:
    def resolve(self, reference: str) -> str:
        value = os.environ.get(reference)
        if not value:
            raise FlagsmithUnavailable("configured Flagsmith credential reference is unavailable")
        return value


class FlagsmithOperations(Protocol):
    def get_state(self, binding: EnvironmentBinding) -> dict[str, Any]: ...

    def set_allocation(
        self, binding: EnvironmentBinding, release_id: UUID, percentage: int
    ) -> None: ...

    def restore_snapshot(self, binding: EnvironmentBinding, snapshot: dict[str, Any]) -> None: ...

    def evaluate_identities(
        self, binding: EnvironmentBinding, identities: list[str]
    ) -> dict[str, str]: ...

    def prepare_experiment(
        self, binding: EnvironmentBinding, experiment_snapshot: dict[str, Any]
    ) -> dict[str, Any]: ...

    def create_experiment(
        self, binding: EnvironmentBinding, native_plan: dict[str, Any]
    ) -> dict[str, Any]: ...

    def verify_created_experiment(
        self, binding: EnvironmentBinding, native_plan: dict[str, Any], experiment_id: int
    ) -> dict[str, Any]: ...

    def start_experiment(
        self, binding: EnvironmentBinding, experiment_id: int
    ) -> dict[str, Any]: ...

    def pause_experiment(
        self, binding: EnvironmentBinding, experiment_id: int
    ) -> dict[str, Any]: ...

    def complete_experiment(
        self, binding: EnvironmentBinding, experiment_id: int, rollout_decision: str
    ) -> dict[str, Any]: ...

    def get_results(self, binding: EnvironmentBinding, experiment_id: int) -> dict[str, Any]: ...


class UnavailableFlagsmithOperations:
    """Fail closed until a verified Flagsmith adapter is configured."""

    def get_state(self, binding: EnvironmentBinding) -> dict[str, Any]:
        raise FlagsmithUnavailable("Flagsmith state inspection is not configured")

    def set_allocation(
        self, binding: EnvironmentBinding, release_id: UUID, percentage: int
    ) -> None:
        raise FlagsmithUnavailable("Flagsmith allocation mutation is not configured")

    def restore_snapshot(self, binding: EnvironmentBinding, snapshot: dict[str, Any]) -> None:
        raise FlagsmithUnavailable("Flagsmith snapshot restore is not configured")

    def evaluate_identities(
        self, binding: EnvironmentBinding, identities: list[str]
    ) -> dict[str, str]:
        raise FlagsmithUnavailable("Flagsmith identity evaluation is not configured")

    def prepare_experiment(
        self, binding: EnvironmentBinding, experiment_snapshot: dict[str, Any]
    ) -> dict[str, Any]:
        raise UnsupportedOperation("Native experiment preparation is not configured")

    def create_experiment(
        self, binding: EnvironmentBinding, native_plan: dict[str, Any]
    ) -> dict[str, Any]:
        raise UnsupportedOperation("Native experiment creation is not configured")

    def verify_created_experiment(
        self, binding: EnvironmentBinding, native_plan: dict[str, Any], experiment_id: int
    ) -> dict[str, Any]:
        raise FlagsmithUnavailable("Native experiment readback is not configured")

    def start_experiment(self, binding: EnvironmentBinding, experiment_id: int) -> dict[str, Any]:
        raise UnsupportedOperation("Native experiment start is not configured")

    def pause_experiment(self, binding: EnvironmentBinding, experiment_id: int) -> dict[str, Any]:
        raise UnsupportedOperation("Native experiment pause is not configured")

    def complete_experiment(
        self, binding: EnvironmentBinding, experiment_id: int, rollout_decision: str
    ) -> dict[str, Any]:
        raise UnsupportedOperation("Native experiment completion is not configured")

    def get_results(self, binding: EnvironmentBinding, experiment_id: int) -> dict[str, Any]:
        raise FlagsmithUnavailable("Native experiment results are not configured")
