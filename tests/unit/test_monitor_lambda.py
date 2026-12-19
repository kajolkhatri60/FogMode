"""Verify monitoring Lambda configuration and runtime guardrails."""

from unittest.mock import MagicMock

from backend.handlers import monitor_lambda


def test_disabled_monitor_does_not_initialize_aws(monkeypatch):
    monkeypatch.setenv(
        "FOGMODE_MONITOR_ENABLED",
        "false",
    )

    factory = MagicMock()

    monkeypatch.setattr(
        monitor_lambda,
        "_build_worker",
        factory,
    )

    result = monitor_lambda.lambda_handler({})

    assert result["status"] == "disabled"
    assert result["summary"] is None

    factory.assert_not_called()


def test_enabled_monitor_limits_batch_size(monkeypatch):
    monkeypatch.setenv(
        "FOGMODE_MONITOR_ENABLED",
        "true",
    )

    worker = MagicMock()

    monkeypatch.setattr(
        monitor_lambda,
        "_build_worker",
        lambda: worker,
    )

    handler = MagicMock(return_value={"status": "ok"})

    monkeypatch.setattr(
        monitor_lambda,
        "handle_monitor_event",
        handler,
    )

    result = monitor_lambda.lambda_handler({"max_journeys": 100})

    assert result["status"] == "ok"

    handler.assert_called_once_with(
        {"max_journeys": 2},
        worker=worker,
    )


def test_monitor_handles_empty_event(monkeypatch):
    monkeypatch.setenv(
        "FOGMODE_MONITOR_ENABLED",
        "true",
    )

    worker = MagicMock()

    monkeypatch.setattr(
        monitor_lambda,
        "_build_worker",
        lambda: worker,
    )

    handler = MagicMock(return_value={"status": "ok"})

    monkeypatch.setattr(
        monitor_lambda,
        "handle_monitor_event",
        handler,
    )

    assert monitor_lambda.lambda_handler(None)["status"] == "ok"

    handler.assert_called_once_with(
        {"max_journeys": 2},
        worker=worker,
    )
