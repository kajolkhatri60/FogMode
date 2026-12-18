import httpx
import pytest

from backend.railway.client import (
    RailRadarClient,
    RailwayErrorCode,
    RailwayProviderError,
)


@pytest.fixture
def mock_client():
    clients = []

    def create(handler):
        transport = httpx.MockTransport(handler)
        http_client = httpx.Client(transport=transport)
        clients.append(http_client)

        return RailRadarClient(
            api_key="test-api-key",
            http_client=http_client,
        )

    yield create

    for client in clients:
        client.close()


def test_successful_live_train_request(mock_client):
    def handler(request):
        assert request.method == "GET"
        assert request.url.host == "api.railradar.in"
        assert request.url.path == "/v1/trains/12919/live"
        assert request.headers["Authorization"] == "Bearer test-api-key"
        assert request.headers["Accept"] == "application/json"

        return httpx.Response(
            200,
            json={
                "success": True,
                "data": {
                    "trainNumber": "12919",
                    "startDate": "2026-12-17",
                    "status": "running",
                    "delayMinutes": 33,
                },
            },
        )

    client = mock_client(handler)
    result = client.get_live_train("12919")

    assert result["trainNumber"] == "12919"
    assert result["delayMinutes"] == 33


def test_preserves_leading_zeros(mock_client):
    def handler(request):
        assert request.url.path == "/v1/trains/00107/live"

        return httpx.Response(
            200,
            json={
                "success": True,
                "data": {"trainNumber": "00107"},
            },
        )

    client = mock_client(handler)

    assert client.get_live_train("00107")["trainNumber"] == "00107"


@pytest.mark.parametrize("status,expected_code", [
    (401, RailwayErrorCode.AUTHENTICATION_FAILED),
    (403, RailwayErrorCode.AUTHENTICATION_FAILED),
    (404, RailwayErrorCode.NOT_FOUND),
    (429, RailwayErrorCode.RATE_LIMITED),
    (500, RailwayErrorCode.PROVIDER_UNAVAILABLE),
    (502, RailwayErrorCode.PROVIDER_UNAVAILABLE),
    (503, RailwayErrorCode.PROVIDER_UNAVAILABLE),
    (400, RailwayErrorCode.REQUEST_FAILED),
    (422, RailwayErrorCode.REQUEST_FAILED),
])
def test_provider_http_errors(mock_client, status, expected_code):
    def handler(request):
        return httpx.Response(status, json={"success": False})

    client = mock_client(handler)

    with pytest.raises(RailwayProviderError) as exc:
        client.get_live_train("12919")

    assert exc.value.code == expected_code
    assert exc.value.status_code == status


@pytest.mark.parametrize("error_type", [
    httpx.ConnectError,
    httpx.ConnectTimeout,
    httpx.ReadTimeout,
])
def test_network_failures(mock_client, error_type):
    def handler(request):
        raise error_type("Simulated network failure", request=request)

    client = mock_client(handler)

    with pytest.raises(RailwayProviderError) as exc:
        client.get_live_train("12919")

    assert exc.value.code == RailwayErrorCode.PROVIDER_UNAVAILABLE


def test_invalid_json_response(mock_client):
    def handler(request):
        return httpx.Response(
            200,
            content=b"<html>Invalid response</html>",
        )

    client = mock_client(handler)

    with pytest.raises(RailwayProviderError) as exc:
        client.get_live_train("12919")

    assert exc.value.code == RailwayErrorCode.INVALID_RESPONSE


@pytest.mark.parametrize("payload", [
    [],
    None,
    {},
    {"success": False, "data": {}},
    {"success": True},
    {"success": True, "data": None},
    {"success": True, "data": []},
    {"success": "true", "data": {}},
])
def test_invalid_response_structure(mock_client, payload):
    def handler(request):
        return httpx.Response(200, json=payload)

    client = mock_client(handler)

    with pytest.raises(RailwayProviderError) as exc:
        client.get_live_train("12919")

    assert exc.value.code == RailwayErrorCode.INVALID_RESPONSE


@pytest.mark.parametrize("train_number", [
    "",
    "abc",
    "12919/other",
    "12919?date=2026-12-18",
    "../12919",
    12919,
    None,
])
def test_rejects_invalid_train_number(mock_client, train_number):
    def handler(request):
        pytest.fail("Invalid input must not trigger an HTTP request")

    client = mock_client(handler)

    with pytest.raises(ValueError, match="Invalid train number"):
        client.get_live_train(train_number)


@pytest.mark.parametrize("api_key", ["", "   "])
def test_rejects_missing_api_key(api_key):
    with pytest.raises(ValueError, match="API key is required"):
        RailRadarClient(api_key=api_key)


def test_does_not_retry_rate_limited_request(mock_client):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(429)

    client = mock_client(handler)

    with pytest.raises(RailwayProviderError):
        client.get_live_train("12919")

    assert len(calls) == 1


def test_does_not_follow_redirects(mock_client):
    calls = []

    def handler(request):
        calls.append(request)

        return httpx.Response(
            302,
            headers={"Location": "https://example.com"},
        )

    client = mock_client(handler)

    with pytest.raises(RailwayProviderError) as exc:
        client.get_live_train("12919")

    assert exc.value.code == RailwayErrorCode.REQUEST_FAILED
    assert len(calls) == 1


def test_sensitive_provider_payload_is_not_exposed(mock_client):
    def handler(request):
        return httpx.Response(
            401,
            json={"error": "Sensitive test-api-key details"},
        )

    client = mock_client(handler)

    with pytest.raises(RailwayProviderError) as exc:
        client.get_live_train("12919")

    assert "test-api-key" not in str(exc.value)
    assert "Sensitive" not in str(exc.value)


def test_client_closes_owned_http_connection():
    client = RailRadarClient(api_key="test-api-key")

    client.close()

    assert client._client.is_closed


def test_client_does_not_close_external_connection():
    transport = httpx.MockTransport(
        lambda request: httpx.Response(200)
    )

    with httpx.Client(transport=transport) as http_client:
        client = RailRadarClient(
            api_key="test-api-key",
            http_client=http_client,
        )

        client.close()

        assert not http_client.is_closed


def test_get_live_train_passes_optional_start_date(mock_client):
    from datetime import date, datetime

    seen_urls: list[str] = []

    def handler(request):
        seen_urls.append(str(request.url))
        return httpx.Response(
            200,
            json={"success": True, "data": {"trainNumber": "12919"}},
        )

    client = mock_client(handler)

    assert client.get_live_train("12919")["trainNumber"] == "12919"
    assert client.get_live_train("12919", start_date=date(2026, 12, 17))["trainNumber"] == "12919"

    assert seen_urls[0].endswith("/v1/trains/12919/live")
    assert "date=2026-12-17" in seen_urls[1]

    for bad_date in ("2026-12-17", datetime(2026, 12, 17, 0, 0), 20261217):
        with pytest.raises(ValueError):
            client.get_live_train("12919", start_date=bad_date)  # type: ignore[arg-type]
