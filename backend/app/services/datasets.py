from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.errors import ApiError
from app.models import Dataset, DatasetTask
from app.schemas import DatasetCreate
from app.services.common import canonical_hash, isoformat


def _source_task(task: dict[str, Any]) -> dict[str, Any]:
    value = {
        "id": task["external_id"],
        "category": task["category"],
        "expected": task["expected"],
    }
    task_input = task["input"]
    if {"task_input", "tool_fixtures", "required_tools"}.issubset(task_input):
        value["input"] = task_input["task_input"]
        value["tool_fixtures"] = task_input["tool_fixtures"]
        value["required_tools"] = task_input["required_tools"]
    else:
        value["input"] = task_input
    return value


def dataset_checksum(tasks: list[dict[str, Any]]) -> str:
    return canonical_hash([_source_task(task) for task in tasks])


def serialize_dataset(dataset: Dataset) -> dict[str, Any]:
    return {
        "id": str(dataset.id),
        "name": dataset.name,
        "schema_version": dataset.schema_version,
        "checksum": dataset.checksum,
        "task_count": dataset.task_count,
        "source": dataset.source,
        "generator_metadata": dataset.generator_metadata,
        "created_at": isoformat(dataset.created_at),
    }


def create_dataset(
    session: Session,
    body: DatasetCreate,
    idempotency_key: str,
) -> Dataset:
    values = [task.model_dump(mode="json") for task in body.tasks]
    actual_checksum = dataset_checksum(values)
    if actual_checksum != body.checksum:
        raise ApiError(
            422,
            "dataset_checksum_mismatch",
            "Dataset checksum does not match its task content",
            {"expected": body.checksum, "actual": actual_checksum},
        )
    request_value = body.model_dump(mode="json")
    request_hash = canonical_hash(request_value)
    prior = session.scalar(select(Dataset).where(Dataset.idempotency_key == idempotency_key))
    if prior is not None:
        if prior.request_hash != request_hash:
            raise ApiError(
                409, "idempotency_conflict", "Idempotency-Key was used with another dataset"
            )
        return prior
    if session.scalar(select(Dataset.id).where(Dataset.name == body.name)) is not None:
        raise ApiError(409, "dataset_name_exists", "Dataset name already exists")
    dataset = Dataset(
        name=body.name,
        schema_version=body.schema_version,
        checksum=actual_checksum,
        task_count=body.task_count,
        source=body.source,
        idempotency_key=idempotency_key,
        request_hash=request_hash,
        generator_metadata=body.generator_metadata,
    )
    session.add(dataset)
    session.flush()
    session.add_all(
        [
            DatasetTask(
                dataset_id=dataset.id,
                external_id=task.external_id,
                category=task.category,
                input=task.input,
                expected=task.expected,
            )
            for task in body.tasks
        ]
    )
    session.flush()
    return dataset


def get_dataset_tasks(session: Session, dataset_id: UUID) -> list[DatasetTask]:
    return list(
        session.scalars(
            select(DatasetTask)
            .where(DatasetTask.dataset_id == dataset_id)
            .order_by(DatasetTask.external_id)
        )
    )
