"""Unit tests for Secrets Manager secret loading and fail-closed LIVE DI."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import MagicMock, patch

from botocore.exceptions import ClientError

from backend.handlers.journey_api import (
    _build_refresh_service,
    _load_railradar_api_key,
)


def test_load_railradar_api_key_missing_arn(monkeypatch) -> None:
    monkeypatch.delenv("RAILRADAR_API_KEY_SECRET_ARN", raising=False)
    assert _load_railradar_api_key() is None


def test_load_railradar_api_key_raw_string(monkeypatch) -> None:
    monkeypatch.setenv("RAILRADAR_API_KEY_SECRET_ARN", "arn:aws:secretsmanager:ap-southeast-2:123:secret:rr")
    monkeypatch.setenv("RAILRADAR_QUOTA_PERIOD_START", "2026-12-01T00:00:00+00:00")
    monkeypatch.setenv("RAILRADAR_QUOTA_PERIOD_END", "2027-01-01T00:00:00+00:00")
    client = MagicMock()
    client.get_secret_value.return_value = {"SecretString": "  rr_live_token  "}

    with patch("backend.handlers.journey_api.boto3.client", return_value=client) as boto_client:
        assert _load_railradar_api_key() == "rr_live_token"
        boto_client.assert_called_once_with("secretsmanager")
        client.get_secret_value.assert_called_once_with(
            SecretId="arn:aws:secretsmanager:ap-southeast-2:123:secret:rr"
        )


def test_load_railradar_api_key_json_payload(monkeypatch) -> None:
    monkeypatch.setenv("RAILRADAR_API_KEY_SECRET_ARN", "arn:aws:secretsmanager:ap-southeast-2:123:secret:rr")
    client = MagicMock()
    client.get_secret_value.return_value = {"SecretString": '{"railradar_api_key": "rr_json_key"}'}

    with patch("backend.handlers.journey_api.boto3.client", return_value=client):
        assert _load_railradar_api_key() == "rr_json_key"


def test_load_railradar_api_key_invalid_json_returns_none(monkeypatch) -> None:
    monkeypatch.setenv("RAILRADAR_API_KEY_SECRET_ARN", "arn:aws:secretsmanager:ap-southeast-2:123:secret:rr")
    client = MagicMock()
    client.get_secret_value.return_value = {"SecretString": "{not-json"}

    with patch("backend.handlers.journey_api.boto3.client", return_value=client):
        assert _load_railradar_api_key() is None


def test_build_refresh_service_fails_closed_without_tables(monkeypatch) -> None:
    monkeypatch.delenv("TRAIN_CACHE_TABLE_NAME", raising=False)
    monkeypatch.delenv("ACTIVITY_TABLE_NAME", raising=False)
    ddb = MagicMock()
    now = datetime(2026, 12, 18, 6, 0, tzinfo=UTC)

    assert _build_refresh_service(ddb, now) is None


def test_build_refresh_service_fails_closed_on_secret_error(monkeypatch) -> None:
    monkeypatch.setenv("TRAIN_CACHE_TABLE_NAME", "fogmode-train-cache")
    monkeypatch.setenv("ACTIVITY_TABLE_NAME", "fogmode-activity")
    monkeypatch.setenv("RAILRADAR_API_KEY_SECRET_ARN", "arn:aws:secretsmanager:ap-southeast-2:123:secret:rr")
    sm = MagicMock()
    sm.get_secret_value.side_effect = ClientError(
        {"Error": {"Code": "AccessDeniedException", "Message": "denied"}},
        "GetSecretValue",
    )
    ddb = MagicMock()
    now = datetime(2026, 12, 18, 6, 0, tzinfo=UTC)

    with patch("backend.handlers.journey_api.boto3.client", return_value=sm):
        assert _build_refresh_service(ddb, now) is None


def test_build_refresh_service_wires_dependencies(monkeypatch) -> None:
    monkeypatch.setenv("TRAIN_CACHE_TABLE_NAME", "fogmode-train-cache")
    monkeypatch.setenv("ACTIVITY_TABLE_NAME", "fogmode-activity")
    monkeypatch.setenv("RAILRADAR_API_KEY_SECRET_ARN", "arn:aws:secretsmanager:ap-southeast-2:123:secret:rr")
    monkeypatch.setenv("RAILRADAR_QUOTA_PERIOD_START", "2026-12-01T00:00:00+00:00")
    monkeypatch.setenv("RAILRADAR_QUOTA_PERIOD_END", "2027-01-01T00:00:00+00:00")

    sm = MagicMock()
    sm.get_secret_value.return_value = {"SecretString": "rr_test_key"}
    ddb_client = MagicMock()

    def _client(service_name: str):
        return sm if service_name == "secretsmanager" else ddb_client

    ddb_resource = MagicMock()
    now = datetime(2026, 12, 18, 6, 0, tzinfo=UTC)

    with patch("backend.handlers.journey_api.boto3.client", side_effect=_client):
        service = _build_refresh_service(ddb_resource, now)

    assert service is not None
    assert service.cache.table is ddb_resource.Table.return_value
    assert service.quota.table_name == "fogmode-activity"
    ddb_resource.Table.assert_called_once_with("fogmode-train-cache")


def test_build_refresh_service_missing_quota_window_returns_none(monkeypatch) -> None:
    monkeypatch.setenv("TRAIN_CACHE_TABLE_NAME", "fogmode-train-cache")
    monkeypatch.setenv("ACTIVITY_TABLE_NAME", "fogmode-activity")
    monkeypatch.setenv("RAILRADAR_API_KEY_SECRET_ARN", "arn:aws:secretsmanager:ap-southeast-2:123:secret:rr")
    monkeypatch.delenv("RAILRADAR_QUOTA_PERIOD_START", raising=False)
    monkeypatch.delenv("RAILRADAR_QUOTA_PERIOD_END", raising=False)

    service = _build_refresh_service(MagicMock(), datetime(2026, 12, 18, 6, 0, tzinfo=UTC))
    assert service is None
