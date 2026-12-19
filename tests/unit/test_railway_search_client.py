from datetime import date, datetime

import httpx
import pytest

from backend.railway.client import RailRadarClient

TRAVEL_DATE = date(2026, 12, 18)


@pytest.fixture
def make_client():
    clients = []

    def create(handler):
        http_client = httpx.Client(
            transport=httpx.MockTransport(handler)
        )
        clients.append(http_client)

        return RailRadarClient(
            api_key="test-key",
            http_client=http_client,
        )

    yield create

    for client in clients:
        client.close()


def test_search_trains_request(make_client):
    payload = {
        "trains": [{"train": {"number": "22436"}}],
        "count": 1,
    }

    def handler(request):
        assert request.method == "GET"
        assert request.url.path == "/v1/trains/between/NDLS/CNB"

        assert dict(request.url.params) == {
            "date": "2026-12-18",
            "live": "false",
        }

        assert request.headers["Authorization"] == "Bearer test-key"

        return httpx.Response(
            200,
            json={"success": True, "data": payload},
        )

    client = make_client(handler)

    assert client.search_trains(
        "NDLS", "CNB", TRAVEL_DATE
    ) == payload


def test_search_returns_no_trains(make_client):
    def handler(request):
        return httpx.Response(
            200,
            json={
                "success": True,
                "data": {"trains": [], "count": 0},
            },
        )

    client = make_client(handler)

    result = client.search_trains(
        "NDLS", "CNB", TRAVEL_DATE
    )

    assert result["trains"] == []
    assert result["count"] == 0


@pytest.mark.parametrize(
    ("origin", "destination", "travel_date"),
    [
        ("ndls", "CNB", TRAVEL_DATE),
        ("NDLS", "cnb", TRAVEL_DATE),
        ("", "CNB", TRAVEL_DATE),
        ("NDLS", "", TRAVEL_DATE),
        ("NDLS", "NDLS", TRAVEL_DATE),
        ("NDLS@", "CNB", TRAVEL_DATE),
        ("NDLS", "CNB@", TRAVEL_DATE),
        (None, "CNB", TRAVEL_DATE),
        ("NDLS", None, TRAVEL_DATE),
        ("NDLS", "CNB", "2026-12-18"),
        ("NDLS", "CNB", datetime(2026, 12, 18)),
        ("NDLS", "CNB", None),
    ],
)
def test_search_invalid_parameters(
    make_client, origin, destination, travel_date
):
    def handler(request):
        pytest.fail("Invalid input must not consume API quota")

    client = make_client(handler)

    with pytest.raises((ValueError, TypeError)):
        client.search_trains(
            origin, destination, travel_date
        )


def test_station_coaches_request(make_client):
    payload = {
        "trainNumber": "12919",
        "station": "NDLS",
        "totalCoaches": 20,
        "formation": ["S1", "S2", "B1", "B2"],
    }

    def handler(request):
        assert request.method == "GET"
        assert request.url.path == "/v1/trains/12919/coaches/NDLS"
        assert request.headers["Authorization"] == "Bearer test-key"

        return httpx.Response(
            200,
            json={"success": True, "data": payload},
        )

    client = make_client(handler)

    assert client.get_station_coaches(
        "12919", "NDLS"
    ) == payload


@pytest.mark.parametrize(
    ("train_number", "station"),
    [
        ("ABC", "NDLS"),
        ("", "NDLS"),
        (12919, "NDLS"),
        (None, "NDLS"),
        ("12919", "ndls"),
        ("12919", ""),
        ("12919", "NDLS@"),
        ("12919", None),
    ],
)
def test_coaches_invalid_parameters(
    make_client, train_number, station
):
    def handler(request):
        pytest.fail("Invalid input must not consume API quota")

    client = make_client(handler)

    with pytest.raises((ValueError, TypeError)):
        client.get_station_coaches(train_number, station)
