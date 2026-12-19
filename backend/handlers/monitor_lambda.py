"""EventBridge-triggered FogMode monitoring Lambda."""

from __future__ import annotations

import os
from functools import lru_cache
from typing import Any

import boto3

from backend.handlers.journey_api import _build_service
from backend.services.live_resolver import CompositeJourneyResolver
from backend.services.monitor_alerts import PersistentMonitorAlerts
from backend.services.monitor_worker import (
    JourneyMonitorWorker,
    handle_monitor_event,
)


def _enabled(name: str) -> bool:
    return os.environ.get(name, "false").lower() == "true"


@lru_cache(maxsize=1)
def _build_worker() -> JourneyMonitorWorker:
    service = _build_service()

    resolver = service.resolver

    if not isinstance(resolver, CompositeJourneyResolver):
        raise TypeError("Unsupported monitoring resolver.")

    alerts = None

    if _enabled("FOGMODE_ALERTS_ENABLED"):
        topic_arn = os.environ["FOGMODE_ALERT_TOPIC_ARN"]

        activity_table = boto3.resource("dynamodb").Table(
            os.environ["ACTIVITY_TABLE_NAME"]
        )

        alerts = PersistentMonitorAlerts(
            activity_table=activity_table,
            sns_client=boto3.client("sns"),
            topic_arn=topic_arn,
        )

    return JourneyMonitorWorker(
        journey_repo=service.repository,
        resolver=resolver,
        alerts=alerts,
        interval_seconds=180,
        lease_seconds=60,
        page_size=25,
    )


def lambda_handler(
    event: dict[str, Any] | None,
    context: Any = None,
) -> dict[str, Any]:
    del context

    if not _enabled("FOGMODE_MONITOR_ENABLED"):
        return {
            "status": "disabled",
            "summary": None,
        }

    payload = dict(event or {})

    # Bound each invocation to protect railway quota and Lambda runtime.
    payload["max_journeys"] = min(
        2,
        max(1, int(payload.get("max_journeys", 2))),
    )

    return handle_monitor_event(
        payload,
        worker=_build_worker(),
    )
