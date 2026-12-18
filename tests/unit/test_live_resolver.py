"""Unit tests for CompositeJourneyResolver."""

from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from backend.models.assessment import AssessmentMethod, EvidenceQuality, RiskLevel
from backend.models.dashboard import JourneyResponse
from backend.models.journey import CreateJourneyRequest, DataMode
from backend.models.railway import (
    DataProvenance,
    Freshness,
    TrainSnapshot,
    TrainStatus,
)
from backend.services.live_resolver import CompositeJourneyResolver
from backend.services.railway_refresh import EvidenceMode, RailwayEvidence
from backend.services.replay_resolver import (
    JourneyDataUnavailableError,
    ReplayJourneyResolver,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
NORMAL_FIXTURE = REPO_ROOT / "data" / "scenarios" / "journey_normal.json"


def _sample_request(data_mode: DataMode) -> CreateJourneyRequest:
    fixture = JourneyResponse.model_validate_json(
        NORMAL_FIXTURE.read_text(encoding="utf-8")
    )
    return CreateJourneyRequest(
        legs=[
            {
                "train_number": leg.train_number,
                "origin_start_date": leg.origin_start_date,
                "from_station": leg.from_station,
                "to_station": leg.to_station,
                "from_stop_sequence": leg.from_stop_sequence,
                "to_stop_sequence": leg.to_stop_sequence,
                "coach": leg.coach,
            }
            for leg in fixture.legs
        ],
        connection_station=fixture.connection_station,
        passenger_profile=fixture.passenger_profile,
        data_mode=data_mode,
    )


def _snapshot(
    train_number: str,
    station_code: str,
    origin_start_date: date,
) -> TrainSnapshot:
    ts = datetime(2026, 12, 18, 6, 0, tzinfo=UTC)
    return TrainSnapshot(
        train_number=train_number,
        origin_start_date=origin_start_date,
        station_code=station_code,
        stop_sequence=2,
        scheduled_arrival=ts,
        scheduled_departure=ts,
        expected_arrival=ts,
        expected_departure=ts,
        actual_arrival=None,
        actual_departure=None,
        platform="3",
        status=TrainStatus.RUNNING,
        timing_provenance=DataProvenance.PREDICTED,
        platform_provenance=DataProvenance.UNKNOWN,
        source="railradar",
        source_updated_at=ts,
        fetched_at=ts,
        freshness=Freshness.FRESH,
    )


def test_live_disabled_fails_closed() -> None:
    replay = ReplayJourneyResolver(fixture_path=NORMAL_FIXTURE, enabled=True)
    resolver = CompositeJourneyResolver(
        replay_resolver=replay,
        refresh_service=MagicMock(),
        live_enabled=False,
    )
    now = datetime(2026, 12, 18, 5, 0, tzinfo=UTC)

    with pytest.raises(JourneyDataUnavailableError):
        resolver(_sample_request(DataMode.LIVE), "j_test_1", now)


def test_live_unavailable_evidence_raises() -> None:
    replay = ReplayJourneyResolver(fixture_path=NORMAL_FIXTURE, enabled=True)
    refresh = MagicMock()
    refresh.get_evidence.side_effect = [
        RailwayEvidence(
            snapshot=_snapshot("12951", "BCT", date(2026, 12, 18)),
            mode=EvidenceMode.LIVE,
            reason="fresh",
        ),
        RailwayEvidence(
            snapshot=None,
            mode=EvidenceMode.UNAVAILABLE,
            reason="quota_exhausted",
        ),
    ]
    resolver = CompositeJourneyResolver(
        replay_resolver=replay,
        refresh_service=refresh,
        live_enabled=True,
    )
    now = datetime(2026, 12, 18, 5, 0, tzinfo=UTC)

    with pytest.raises(JourneyDataUnavailableError):
        resolver(_sample_request(DataMode.LIVE), "j_test_2", now)


def test_live_with_cached_leg_downgrades_mode_and_sets_unknown_risk() -> None:
    replay = ReplayJourneyResolver(fixture_path=NORMAL_FIXTURE, enabled=True)
    refresh = MagicMock()
    req = _sample_request(DataMode.LIVE)
    leg0, leg1 = req.legs[0], req.legs[1]
    refresh.get_evidence.side_effect = [
        RailwayEvidence(
            snapshot=_snapshot(
                leg0.train_number,
                req.connection_station,
                leg0.origin_start_date,
            ),
            mode=EvidenceMode.LIVE,
            reason="fresh",
        ),
        RailwayEvidence(
            snapshot=_snapshot(
                leg1.train_number,
                req.connection_station,
                leg1.origin_start_date,
            ),
            mode=EvidenceMode.CACHED,
            reason="cooldown",
        ),
    ]
    resolver = CompositeJourneyResolver(
        replay_resolver=replay,
        refresh_service=refresh,
        live_enabled=True,
    )
    now = datetime(2026, 12, 18, 5, 0, tzinfo=UTC)

    journey = resolver(req, "j_test_3", now)
    assert journey.data_mode == DataMode.CACHED
    assert journey.assessment.risk_level == RiskLevel.LIKELY_INFEASIBLE
    assert journey.assessment.miss_probability is None
    assert journey.assessment.method == AssessmentMethod.INSUFFICIENT_DATA
    assert journey.assessment.evidence_quality == EvidenceQuality.INSUFFICIENT
    assert journey.assessment.miss_probability is None


def test_replay_delegates_to_fixture_resolver() -> None:
    replay = ReplayJourneyResolver(fixture_path=NORMAL_FIXTURE, enabled=True)
    resolver = CompositeJourneyResolver(
        replay_resolver=replay,
        refresh_service=None,
        live_enabled=False,
    )
    now = datetime(2026, 12, 18, 5, 0, tzinfo=UTC)

    journey = resolver(_sample_request(DataMode.REPLAY), "j_test_4", now)
    assert journey.data_mode == DataMode.REPLAY
    assert journey.journey_id == "j_test_4"


def test_live_enabled_without_refresh_service_fails_closed() -> None:
    replay = ReplayJourneyResolver(fixture_path=NORMAL_FIXTURE, enabled=True)
    resolver = CompositeJourneyResolver(
        replay_resolver=replay,
        refresh_service=None,
        live_enabled=True,
    )
    now = datetime(2026, 12, 18, 5, 0, tzinfo=UTC)

    with pytest.raises(JourneyDataUnavailableError):
        resolver(_sample_request(DataMode.LIVE), "j_test_5", now)


def test_live_missing_snapshot_raises_unavailable() -> None:
    replay = ReplayJourneyResolver(fixture_path=NORMAL_FIXTURE, enabled=True)
    refresh = MagicMock()
    req = _sample_request(DataMode.LIVE)
    leg1 = req.legs[1]
    refresh.get_evidence.side_effect = [
        RailwayEvidence(
            snapshot=None,
            mode=EvidenceMode.LIVE,
            reason="empty",
        ),
        RailwayEvidence(
            snapshot=_snapshot(
                leg1.train_number,
                req.connection_station,
                leg1.origin_start_date,
            ),
            mode=EvidenceMode.LIVE,
            reason="fresh",
        ),
    ]
    resolver = CompositeJourneyResolver(
        replay_resolver=replay,
        refresh_service=refresh,
        live_enabled=True,
    )
    now = datetime(2026, 12, 18, 5, 0, tzinfo=UTC)

    with pytest.raises(JourneyDataUnavailableError):
        resolver(req, "j_test_6", now)


def test_cold_cache_two_leg_quota_deferred_fails_closed() -> None:
    replay = ReplayJourneyResolver(fixture_path=NORMAL_FIXTURE, enabled=True)
    refresh = MagicMock()
    refresh.get_evidence.side_effect = [
        RailwayEvidence(
            snapshot=_snapshot("12919", "KYN", date(2026, 12, 17)),
            mode=EvidenceMode.LIVE,
            reason="fresh",
        ),
        RailwayEvidence(
            snapshot=None,
            mode=EvidenceMode.UNAVAILABLE,
            reason="QUOTA_DEFERRED",
        ),
    ]
    resolver = CompositeJourneyResolver(
        replay_resolver=replay,
        refresh_service=refresh,
        live_enabled=True,
    )
    now = datetime(2026, 12, 18, 8, 15, tzinfo=UTC)

    with pytest.raises(JourneyDataUnavailableError):
        resolver(_sample_request(DataMode.LIVE), "j_cold_deferred", now)

    assert refresh.get_evidence.call_count == 2
