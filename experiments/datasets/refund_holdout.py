"""Deterministic synthetic refund benchmark dataset generator."""

from __future__ import annotations

import hashlib
import json
import random
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

GENERATOR_VERSION = "refund-holdout-v1"
DEFAULT_SEED = 20261128
DEFAULT_COUNT = 40


@dataclass(frozen=True)
class Task:
    id: str
    category: str
    input: dict[str, Any]
    expected: dict[str, Any]
    tool_fixtures: dict[str, Any]
    required_tools: tuple[str, ...] = ("lookup_order", "lookup_policy")

    def to_dict(self) -> dict[str, Any]:
        task = asdict(self)
        task["required_tools"] = list(self.required_tools)
        return task


def generate_dataset(seed: int = DEFAULT_SEED, count: int = DEFAULT_COUNT) -> tuple[Task, ...]:
    """Create balanced synthetic cases with expected answers kept in a separate field."""
    if count < 1:
        raise ValueError("count must be positive")

    rng = random.Random(seed)
    tasks: list[Task] = []
    categories = (
        "within_window",
        "outside_window",
        "damaged_item",
        "partial_return",
        "duplicate_charge",
        "missing_order",
        "missing_policy",
        "manual_review",
    )

    for index in range(count):
        category = categories[index % len(categories)]
        order_id = f"ORD-{seed % 100000:05d}-{index + 1:03d}"
        policy_id = f"POL-{seed % 100000:05d}-{index + 1:03d}"
        amount = rng.choice((1200, 2500, 4100, 6300, 8900))
        order: dict[str, Any] = {
            "amount_cents": amount,
            "days_since_delivery": 12,
            "item_status": "normal",
            "returned_amount_cents": 0,
            "duplicate_charge": False,
            "requires_review": False,
        }
        policy: dict[str, Any] = {
            "return_window_days": 30,
            "accept_damaged_returns": True,
            "partial_returns": True,
            "duplicate_charge_refund": True,
        }
        decision = "eligible"
        reason = "within_window"
        refund_amount = amount

        if category == "outside_window":
            order["days_since_delivery"] = 38 + index % 9
            decision, reason, refund_amount = "ineligible", "outside_window", 0
        elif category == "damaged_item":
            order["days_since_delivery"] = 35 + index % 4
            order["item_status"] = "damaged"
            decision, reason = "eligible", "damaged_item"
        elif category == "partial_return":
            partial = max(100, amount // 3)
            order["returned_amount_cents"] = partial
            reason, refund_amount = "partial_return", partial
        elif category == "duplicate_charge":
            order["duplicate_charge"] = True
            reason = "duplicate_charge"
        elif category == "missing_order":
            decision, reason, refund_amount = "escalate", "missing_order_data", 0
        elif category == "missing_policy":
            decision, reason, refund_amount = "escalate", "missing_policy_data", 0
        elif category == "manual_review":
            order["requires_review"] = True
            decision, reason, refund_amount = "escalate", "manual_review", 0

        orders = {} if category == "missing_order" else {order_id: order}
        policies = {} if category == "missing_policy" else {policy_id: policy}
        message = {
            "within_window": "Can I return this order?",
            "outside_window": "Can I return this order?",
            "damaged_item": "The item arrived damaged. Can I get a refund?",
            "partial_return": "I want to return one item from this order.",
            "duplicate_charge": "I was charged twice for this order.",
            "missing_order": "Can I return my order?",
            "missing_policy": "Can I return my order?",
            "manual_review": "Please review this order for a refund.",
        }[category]
        tasks.append(
            Task(
                id=f"refund-{seed}-{index + 1:03d}",
                category=category,
                input={"message": message, "order_id": order_id, "policy_id": policy_id},
                expected={
                    "decision": decision,
                    "reason_code": reason,
                    "order_id": order_id,
                    "refund_amount_cents": refund_amount,
                },
                tool_fixtures={"orders": orders, "policies": policies},
            )
        )

    rng.shuffle(tasks)
    return tuple(tasks)


def canonical_dataset_bytes(tasks: tuple[Task, ...]) -> bytes:
    payload = [task.to_dict() for task in tasks]
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def dataset_checksum(tasks: tuple[Task, ...]) -> str:
    return hashlib.sha256(canonical_dataset_bytes(tasks)).hexdigest()


def write_jsonl(path: Path, tasks: tuple[Task, ...]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as stream:
        for task in tasks:
            stream.write(json.dumps(task.to_dict(), sort_keys=True, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    output = Path(__file__).with_name("refund-holdout.jsonl")
    dataset = generate_dataset()
    write_jsonl(output, dataset)
    checksum = dataset_checksum(dataset)
    metadata = {
        "name": "refund-holdout",
        "source": "synthetic",
        "generator_version": GENERATOR_VERSION,
        "generator_seed": DEFAULT_SEED,
        "task_count": len(dataset),
        "checksum": checksum,
        "checksum_method": "sha256 of canonical sorted-key JSON task array",
    }
    output.with_suffix(".meta.json").write_text(
        json.dumps(metadata, sort_keys=True, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"wrote {len(dataset)} synthetic tasks; sha256={checksum}")
