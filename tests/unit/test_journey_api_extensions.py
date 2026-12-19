import json
from pathlib import Path
from unittest.mock import MagicMock

from backend.handlers.journey_api import handle_request
from backend.models.dashboard import JourneyResponse

AUTH_HEADERS = {"Authorization": "Bearer fogmode-test-owner-token-1234567890"}


def test_replay_scenarios_list_and_step() -> None:
    service = MagicMock()

    catalog = handle_request(
        {
            "rawPath": "/v1/replay/scenarios",
            "requestContext": {"http": {"method": "GET"}},
            "headers": AUTH_HEADERS,
        },
        service=service,
    )
    assert catalog["statusCode"] == 200
    body = json.loads(catalog["body"])
    assert "DELAY_ESCALATION" in body["scenarios"]

    step_resp = handle_request(
        {
            "rawPath": "/v1/replay/scenarios",
            "queryStringParameters": {"scenario": "INFEASIBLE_PLAN_B", "step": "0"},
            "requestContext": {"http": {"method": "GET"}},
            "headers": AUTH_HEADERS,
        },
        service=service,
    )
    assert step_resp["statusCode"] == 200
    step_body = json.loads(step_resp["body"])
    assert step_body["plan_b_recommended"] is True
    assert step_body["assessment"]["miss_probability"] is None


def test_journey_rescue_endpoint_returns_unverified_caveat() -> None:
    fixture = Path("data/scenarios/journey_high_risk.json")
    journey = JourneyResponse.model_validate_json(fixture.read_text(encoding="utf-8"))

    service = MagicMock()
    service.get.return_value = journey

    resp = handle_request(
        {
            "rawPath": f"/v1/journeys/{journey.journey_id}/rescue",
            "requestContext": {"http": {"method": "GET"}},
            "headers": AUTH_HEADERS,
        },
        service=service,
    )
    assert resp["statusCode"] == 200
    body = json.loads(resp["body"])
    assert body["journey_id"] == journey.journey_id
    assert body["ticket_availability_verified"] is False
    assert len(body["options"]) >= 2


def test_replay_timeline_is_stable_and_explicitly_labelled() -> None:
    service = MagicMock()

    event = {
        "rawPath": "/v1/replay/scenarios",
        "requestContext": {
            "http": {
                "method": "GET",
            },
        },
        "headers": AUTH_HEADERS,
        "queryStringParameters": {
            "scenario": "DELAY_ESCALATION",
            "step": "0",
        },
    }

    first_response = handle_request(event, service=service)
    assert first_response["statusCode"] == 200
    first = json.loads(first_response["body"])

    event["queryStringParameters"]["step"] = "1"

    second_response = handle_request(event, service=service)
    assert second_response["statusCode"] == 200
    second = json.loads(second_response["body"])

    assert first["base_time"] == second["base_time"]
    assert first["data_mode"] == second["data_mode"] == "REPLAY"
    assert first["offset_minutes"] == 0
    assert second["offset_minutes"] == 10

    assert first["assessment"]["risk_level"] == "CAUTION"
    assert second["assessment"]["risk_level"] == "HIGH_RISK"
    assert second["plan_b_recommended"] is True

    event["queryStringParameters"]["step"] = "2"

    invalid_response = handle_request(event, service=service)

    assert invalid_response["statusCode"] == 400
