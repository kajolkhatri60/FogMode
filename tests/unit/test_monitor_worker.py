from datetime import UTC, datetime
from unittest.mock import MagicMock

from backend.models.journey import DataMode
from backend.services.live_resolver import CompositeJourneyResolver
from backend.services.monitor_worker import JourneyMonitorWorker, handle_monitor_event
from backend.services.replay_resolver import ReplayJourneyResolver


def test_monitor_worker_disabled_event_skips_repo() -> None:
    repo = MagicMock()
    replay = MagicMock(spec=ReplayJourneyResolver)
    resolver = CompositeJourneyResolver(replay_resolver=replay, live_enabled=False)
    worker = JourneyMonitorWorker(journey_repo=repo, resolver=resolver, shard_count=2)

    resp = handle_monitor_event({"disabled": True}, worker=worker)
    assert resp["status"] == "disabled"
    repo.query_due_page.assert_not_called()


def test_monitor_worker_scans_shards_and_respects_max_journeys() -> None:
    repo = MagicMock()
    page = MagicMock()
    page.journey_ids = ()
    repo.query_due_page.return_value = page

    replay = MagicMock(spec=ReplayJourneyResolver)
    resolver = CompositeJourneyResolver(
        replay_resolver=replay,
        refresh_service=None,
        live_enabled=False,
    )
    now = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)
    worker = JourneyMonitorWorker(
        journey_repo=repo,
        resolver=resolver,
        shard_count=4,
        clock=lambda: now,
    )

    summary = worker.run_once(max_journeys=10)
    assert summary.shards_scanned == 4
    assert summary.claimed == 0
    assert summary.evaluated == 0
    assert repo.query_due_page.call_count == 4
    assert DataMode.LIVE.value == "LIVE"
