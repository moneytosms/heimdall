def test_inspector_route_is_operator_scoped_and_reports_unconfigured_model(
    client, operator_headers
):
    agent = client.post(
        "/api/v1/agents",
        headers={**operator_headers, "Idempotency-Key": "inspector-agent"},
        json={
            "slug": "inspector-agent",
            "name": "Inspector agent",
            "supported_capabilities": [],
        },
    )
    environment = client.post(
        f"/api/v1/agents/{agent.json()['id']}/environments",
        headers={**operator_headers, "Idempotency-Key": "inspector-environment"},
        json={"name": "staging", "flag_name": "support_agent"},
    )
    body = {
        "agent_id": agent.json()["id"],
        "environment_id": environment.json()["id"],
        "query": "What is the current release state?",
    }

    denied = client.post("/api/v1/inspector/query", json=body)
    assert denied.status_code == 401

    response = client.post("/api/v1/inspector/query", headers=operator_headers, json=body)
    assert response.status_code == 200
    assert response.json() == {
        "answer": "Inspector model is unavailable.",
        "evidence": [],
        "uncertainties": ["No model response was produced."],
        "pending_operation_id": None,
    }
