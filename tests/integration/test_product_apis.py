import json
from unittest.mock import MagicMock

from backend.handlers.journey_api import handle_request


def call(path, query):
    response = handle_request(
        {
            "rawPath": path,
            "headers": {
                "Authorization": "Bearer " + "A" * 43,
            },
            "queryStringParameters": query,
            "requestContext": {
                "http": {"method": "GET"},
            },
        },
        service=MagicMock(),
    )

    return response["statusCode"], json.loads(response["body"])


def test_replay_train_search():
    status, body = call(
        "/v1/trains/search",
        {
            "from": "KYN",
            "to": "BBB",
            "date": "2026-12-18",
            "data_mode": "REPLAY",
        },
    )

    assert status == 200
    assert body["data_mode"] == "REPLAY"
    assert len(body["items"]) >= 2
    assert body["operating_days_verified"] is False


def test_replay_connection_planning():
    status, body = call(
        "/v1/journeys/search",
        {
            "from": "AAA",
            "to": "BBB",
            "date": "2026-12-17",
            "data_mode": "REPLAY",
        },
    )

    assert status == 200
    assert body["data_mode"] == "REPLAY"
    assert body["items"]
    assert body["ticket_availability_verified"] is False
    assert all(len(item["legs"]) == 2 for item in body["items"])


def test_accessibility_changes_navigation_route():
    query = {
        "station": "KYN",
        "from_platform": "2",
        "to_platform": "7",
        "data_mode": "REPLAY",
    }

    status, standard = call(
        "/v1/navigation/route",
        query,
    )

    assert status == 200

    status, accessible = call(
        "/v1/navigation/route",
        {**query, "avoid_stairs": "true"},
    )

    assert status == 200

    assert "BRIDGE" in standard["path"]
    assert "BRIDGE" not in accessible["path"]
    assert "LIFT_A" in accessible["path"]
    assert accessible["duration_seconds"] > standard["duration_seconds"]
    assert accessible["physically_verified"] is False


def test_unverified_live_navigation_is_rejected():
    status, _ = call(
        "/v1/navigation/route",
        {
            "station": "KYN",
            "from_platform": "2",
            "to_platform": "7",
            "data_mode": "LIVE",
        },
    )

    assert status == 503
