from __future__ import annotations

from collections.abc import Mapping
from typing import Any


def lookup_order(order_id: str, orders: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(order_id, str) or not order_id:
        return {"error": "invalid_order_id"}
    order = orders.get(order_id)
    if order is None:
        return {"error": "order_not_found"}
    if not isinstance(order, Mapping):
        return {"error": "invalid_order_fixture"}
    return _without_expected(order)


def lookup_policy(policy_id: str, policies: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(policy_id, str) or not policy_id:
        return {"error": "invalid_policy_id"}
    policy = policies.get(policy_id)
    if policy is None:
        return {"error": "policy_not_found"}
    if not isinstance(policy, Mapping):
        return {"error": "invalid_policy_fixture"}
    return _without_expected(policy)


def _without_expected(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {
            key: _without_expected(item)
            for key, item in value.items()
            if key not in {"expected", "expected_answer"}
        }
    if isinstance(value, list):
        return [_without_expected(item) for item in value]
    return value
