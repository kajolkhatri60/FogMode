"""AWS Lambda handler for EventBridge-scheduled FogMode monitoring."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Any

import boto3

from backend.repositories.journey import DynamoJourneyRepository
from backend.services.live_resolver import CompositeJourneyResolver
from backend.services.monitor_worker import JourneyMonitorWorker, handle_monitor_event
from backend.services.replay_resolver import ReplayJourneyResolver


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@lru_cache(maxsize=1)
def _build_worker() -> JourneyMonitorWorker:
    region = os.environ.get("AWS_REGION", "ap-southeast-2")
    table_name = os.environ["JOURNEYS_TABLE_NAME"]
    fixture_path = Path(
        os.environ.get("REPLAY_FIXTURE_PATH", "data/scenarios/normal_connection.json")
    )
    shard_count = int(os.environ.get("MONITOR_SHARD_COUNT", "8"))
    interval_seconds = int(os.environ.get("MONITOR_INTERVAL_SECONDS", "180"))

    table = boto3.resource("dynamodb", region_name=region).Table(table_name)
    journey_repo = DynamoJourneyRepository(table)
    replay_resolver = ReplayJourneyResolver(
        fixture_path=fixture_path,
        enabled=_env_bool("REPLAY_ENABLED", True),
    )
    resolver = CompositeJourneyResolver(
        replay_resolver=replay_resolver,
        refresh_service=None,
        live_enabled=_env_bool("LIVE_ENABLED", False),
    )
    return JourneyMonitorWorker(
        journey_repo=journey_repo,
        resolver=resolver,
        shard_count=shard_count,
        interval_seconds=interval_seconds,
    )


def lambda_handler(event: dict[str, Any] | None, context: Any = None) -> dict[str, Any]:
    del context
    payload = event or {}
    if not _env_bool("MONITOR_ENABLED", False):
        return {"status": "disabled", "summary": None}
    return handle_monitor_event(payload, worker=_build_worker())
