from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.agents import _idempotency_key
from app.auth import require_operator
from app.dependencies import get_session
from app.errors import ApiError
from app.models import Dataset
from app.schemas import DatasetCreate
from app.services.datasets import create_dataset, get_dataset_tasks, serialize_dataset

router = APIRouter()


@router.get("/datasets")
def list_datasets(
    session: Session = Depends(get_session),
    _: str = Depends(require_operator),
    limit: int = Query(default=50, ge=1, le=100),
    cursor: UUID | None = None,
):
    statement = select(Dataset).order_by(Dataset.id).limit(limit + 1)
    if cursor is not None:
        statement = statement.where(Dataset.id > cursor)
    rows = list(session.scalars(statement))
    has_more = len(rows) > limit
    rows = rows[:limit]
    return {
        "items": [serialize_dataset(item) for item in rows],
        "next_cursor": str(rows[-1].id) if has_more and rows else None,
    }


@router.post("/datasets", status_code=201)
def register_dataset(
    body: DatasetCreate,
    session: Session = Depends(get_session),
    _: str = Depends(require_operator),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    dataset = create_dataset(session, body, _idempotency_key(idempotency_key))
    session.commit()
    return serialize_dataset(dataset)


@router.get("/datasets/{dataset_id}")
def read_dataset(
    dataset_id: UUID,
    session: Session = Depends(get_session),
    _: str = Depends(require_operator),
):
    dataset = session.get(Dataset, dataset_id)
    if dataset is None:
        raise ApiError(404, "dataset_not_found", "Dataset not found")
    return {
        **serialize_dataset(dataset),
        "tasks": [
            {
                "task_id": str(task.id),
                "external_id": task.external_id,
                "category": task.category,
                "input": task.input,
                "expected": task.expected,
            }
            for task in get_dataset_tasks(session, dataset.id)
        ],
    }
