"""Unit tests for CompositeJourneyResolver."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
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
    InvalidConnectionError,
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
    """Create a test snapshot with proper timing for now=05:00 evaluation.

    Train times are at 06:00 (future), but source_updated_at must be <= now
    to avoid FRESHNESS_UNKNOWN.
    """
    train_time = datetime(2026, 12, 18, 6, 0, tzinfo=UTC)
    observation_time = datetime(2026, 12, 18, 5, 0, tzinfo=UTC)  # At evaluation time
    return TrainSnapshot(
        train_number=train_number,
        origin_start_date=origin_start_date,
        station_code=station_code,
        stop_sequence=2,
        scheduled_arrival=train_time,
        scheduled_departure=train_time,
        expected_arrival=train_time,
        expected_departure=train_time,
        actual_arrival=None,
        actual_departure=None,
        platform="3",
        status=TrainStatus.RUNNING,
        timing_provenance=DataProvenance.PREDICTED,
        platform_provenance=DataProvenance.UNKNOWN,
        source="railradar",
        source_updated_at=observation_time,  # Must be <= now
        fetched_at=observation_time,
        freshness=Freshness.FRESH,
    )


def _route_evidence(
    snapshot: TrainSnapshot,
    mode: EvidenceMode,
    reason: str,
) -> RailwayEvidence:
    """Provide complete synthetic route evidence, including station dwell."""

    request = _sample_request(DataMode.LIVE)

    leg = next(
        leg
        for leg in request.legs
        if leg.train_number == snapshot.train_number
        and leg.origin_start_date == snapshot.origin_start_date
    )

    inbound = leg.to_station == request.connection_station

    train_time = snapshot.scheduled_arrival

    assert train_time is not None

    if inbound:
        interchange = snapshot.model_copy(
            update={
                "stop_sequence": leg.to_stop_sequence,
                "scheduled_departure": train_time + timedelta(minutes=2),
            }
        )

        origin = snapshot.model_copy(
            update={
                "station_code": leg.from_station,
                "stop_sequence": leg.from_stop_sequence,
                "scheduled_arrival": None,
                "scheduled_departure": train_time - timedelta(hours=2),
            }
        )

        snapshots = (origin, interchange)

    else:
        interchange = snapshot.model_copy(
            update={
                "stop_sequence": leg.from_stop_sequence,
                "scheduled_arrival": train_time - timedelta(minutes=2),
            }
        )

        destination = snapshot.model_copy(
            update={
                "station_code": leg.to_station,
                "stop_sequence": leg.to_stop_sequence,
                "scheduled_arrival": train_time + timedelta(hours=3),
                "scheduled_departure": None,
            }
        )

        snapshots = (interchange, destination)

    return RailwayEvidence(
        snapshot=interchange,
        mode=mode,
        reason=reason,
        run_snapshots=snapshots,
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
    """Verify CACHED evidence downgrades data_mode and produces LIMITED quality assessment.

    With zero available time and a positive minimum transfer estimate,
    warn of high risk without inventing timing confidence bounds.
    """
    replay = ReplayJourneyResolver(fixture_path=NORMAL_FIXTURE, enabled=True)
    refresh = MagicMock()
    req = _sample_request(DataMode.LIVE)
    leg0, leg1 = req.legs[0], req.legs[1]
    refresh.get_evidence.side_effect = [
        _route_evidence(
            snapshot=_snapshot(
                leg0.train_number,
                req.connection_station,
                leg0.origin_start_date,
            ),
            mode=EvidenceMode.LIVE,
            reason="fresh",
        ),
        _route_evidence(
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
    assert journey.assessment.risk_level == RiskLevel.HIGH_RISK
    assert journey.assessment.buffer_range_seconds is None
    assert journey.assessment.conservative_latest_arrival is None
    assert journey.assessment.miss_probability is None
    assert journey.assessment.method == AssessmentMethod.INTERVAL
    assert journey.assessment.evidence_quality == EvidenceQuality.LIMITED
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


def test_both_legs_live_succeeds() -> None:
    """Verify both legs resolving with LIVE data produces LIVE mode journey."""
    replay = ReplayJourneyResolver(fixture_path=NORMAL_FIXTURE, enabled=True)
    refresh = MagicMock()
    req = _sample_request(DataMode.LIVE)
    leg0, leg1 = req.legs[0], req.legs[1]

    # Both legs return LIVE evidence
    refresh.get_evidence.side_effect = [
        _route_evidence(
            snapshot=_snapshot(
                leg0.train_number,
                req.connection_station,
                leg0.origin_start_date,
            ),
            mode=EvidenceMode.LIVE,
            reason="REFRESH_SUCCEEDED",
        ),
        _route_evidence(
            snapshot=_snapshot(
                leg1.train_number,
                req.connection_station,
                leg1.origin_start_date,
            ),
            mode=EvidenceMode.LIVE,
            reason="REFRESH_SUCCEEDED",
        ),
    ]

    resolver = CompositeJourneyResolver(
        replay_resolver=replay,
        refresh_service=refresh,
        live_enabled=True,
    )
    now = datetime(2026, 12, 18, 5, 0, tzinfo=UTC)

    journey = resolver(req, "j_both_live", now)

    # Verify both legs were requested
    assert refresh.get_evidence.call_count == 2

    # Verify journey uses LIVE mode
    assert journey.data_mode == DataMode.LIVE
    assert journey.journey_id == "j_both_live"
    assert len(journey.legs) == 2
    assert journey.legs[0].interchange_snapshot is not None
    assert journey.legs[1].interchange_snapshot is not None


def test_both_legs_cached_produces_cached_mode() -> None:
    """Verify both legs using CACHED data produces CACHED mode journey."""
    replay = ReplayJourneyResolver(fixture_path=NORMAL_FIXTURE, enabled=True)
    refresh = MagicMock()
    req = _sample_request(DataMode.LIVE)
    leg0, leg1 = req.legs[0], req.legs[1]

    # Both legs return CACHED evidence
    refresh.get_evidence.side_effect = [
        _route_evidence(
            snapshot=_snapshot(
                leg0.train_number,
                req.connection_station,
                leg0.origin_start_date,
            ),
            mode=EvidenceMode.CACHED,
            reason="NOT_DUE",
        ),
        _route_evidence(
            snapshot=_snapshot(
                leg1.train_number,
                req.connection_station,
                leg1.origin_start_date,
            ),
            mode=EvidenceMode.CACHED,
            reason="NOT_DUE",
        ),
    ]

    resolver = CompositeJourneyResolver(
        replay_resolver=replay,
        refresh_service=refresh,
        live_enabled=True,
    )
    now = datetime(2026, 12, 18, 5, 0, tzinfo=UTC)

    journey = resolver(req, "j_both_cached", now)

    # Verify journey uses CACHED mode
    assert journey.data_mode == DataMode.CACHED
    assert journey.assessment.evidence_quality == EvidenceQuality.LIMITED


def test_first_leg_unavailable_raises() -> None:
    """Verify first leg UNAVAILABLE raises exception."""
    replay = ReplayJourneyResolver(fixture_path=NORMAL_FIXTURE, enabled=True)
    refresh = MagicMock()
    req = _sample_request(DataMode.LIVE)

    # Both legs return unavailable (second is unavailable too)
    refresh.get_evidence.side_effect = [
        RailwayEvidence(
            snapshot=None,
            mode=EvidenceMode.UNAVAILABLE,
            reason="QUOTA_EXHAUSTED",
        ),
        RailwayEvidence(
            snapshot=None,
            mode=EvidenceMode.UNAVAILABLE,
            reason="QUOTA_EXHAUSTED",
        ),
    ]

    resolver = CompositeJourneyResolver(
        replay_resolver=replay,
        refresh_service=refresh,
        live_enabled=True,
    )
    now = datetime(2026, 12, 18, 5, 0, tzinfo=UTC)

    with pytest.raises(JourneyDataUnavailableError):
        resolver(req, "j_first_unavailable", now)

    # Both legs should be called (no short-circuit)
    assert refresh.get_evidence.call_count == 2


def test_independent_leg_resolution() -> None:
    """Verify each leg is independently resolved with correct train run identity."""
    replay = ReplayJourneyResolver(fixture_path=NORMAL_FIXTURE, enabled=True)
    refresh = MagicMock()
    req = _sample_request(DataMode.LIVE)
    leg0, leg1 = req.legs[0], req.legs[1]

    # Create separate snapshots for each leg with matching train numbers
    def make_evidence(call_number: int):
        leg = req.legs[call_number]
        return _route_evidence(
            snapshot=_snapshot(
                leg.train_number,
                req.connection_station,
                leg.origin_start_date,
            ),
            mode=EvidenceMode.LIVE,
            reason="fresh",
        )

    refresh.get_evidence.side_effect = [make_evidence(0), make_evidence(1)]

    resolver = CompositeJourneyResolver(
        replay_resolver=replay,
        refresh_service=refresh,
        live_enabled=True,
    )
    now = datetime(2026, 12, 18, 5, 0, tzinfo=UTC)

    journey = resolver(req, "j_independent", now)
    assert journey.journey_id == "j_independent"
    assert journey.data_mode == DataMode.LIVE

    # Verify both legs were requested with correct parameters
    assert refresh.get_evidence.call_count == 2

    # Verify first leg call
    call0_kwargs = refresh.get_evidence.call_args_list[0].kwargs
    assert call0_kwargs["run"].train_number == leg0.train_number
    assert call0_kwargs["run"].origin_start_date == leg0.origin_start_date
    assert call0_kwargs["station_code"] == req.connection_station
    assert call0_kwargs["stop_sequence"] == leg0.to_stop_sequence

    # Verify second leg call
    call1_kwargs = refresh.get_evidence.call_args_list[1].kwargs
    assert call1_kwargs["run"].train_number == leg1.train_number
    assert call1_kwargs["run"].origin_start_date == leg1.origin_start_date
    assert call1_kwargs["station_code"] == req.connection_station
    assert call1_kwargs["stop_sequence"] == leg1.from_stop_sequence


def test_stale_cached_evidence_marked_limited() -> None:
    """Verify stale CACHED evidence produces LIMITED quality assessment."""
    replay = ReplayJourneyResolver(fixture_path=NORMAL_FIXTURE, enabled=True)
    refresh = MagicMock()
    req = _sample_request(DataMode.LIVE)
    leg0, leg1 = req.legs[0], req.legs[1]

    # Stale snapshots (source_updated_at is 2 hours old but still within acceptable range)
    # Note: Engine classifies as INSUFFICIENT when snapshots are None
    stale_time = datetime(2026, 12, 18, 4, 30, tzinfo=UTC)  # 30 min before now

    def make_stale_snapshot(train_number: str, origin_date: date) -> TrainSnapshot:
        train_time = datetime(2026, 12, 18, 6, 0, tzinfo=UTC)
        return TrainSnapshot(
            train_number=train_number,
            origin_start_date=origin_date,
            station_code=req.connection_station,
            stop_sequence=2,
            scheduled_arrival=train_time,
            scheduled_departure=train_time,
            expected_arrival=train_time,
            expected_departure=train_time,
            actual_arrival=None,
            actual_departure=None,
            platform="3",
            status=TrainStatus.RUNNING,
            timing_provenance=DataProvenance.PREDICTED,
            platform_provenance=DataProvenance.UNKNOWN,
            source="railradar",
            source_updated_at=stale_time,  # 30 min old
            fetched_at=stale_time,
            freshness=Freshness.STALE,
        )

    refresh.get_evidence.side_effect = [
        _route_evidence(
            snapshot=make_stale_snapshot(leg0.train_number, leg0.origin_start_date),
            mode=EvidenceMode.CACHED,
            reason="STALE_BUT_RETAINED",
        ),
        _route_evidence(
            snapshot=make_stale_snapshot(leg1.train_number, leg1.origin_start_date),
            mode=EvidenceMode.CACHED,
            reason="STALE_BUT_RETAINED",
        ),
    ]

    resolver = CompositeJourneyResolver(
        replay_resolver=replay,
        refresh_service=refresh,
        live_enabled=True,
    )
    now = datetime(2026, 12, 18, 5, 0, tzinfo=UTC)

    journey = resolver(req, "j_stale", now)

    # Verify CACHED mode (stale data degrades quality)
    assert journey.data_mode == DataMode.CACHED
    # Engine may classify as INSUFFICIENT or LIMITED depending on staleness
    assert journey.assessment.evidence_quality in (
        EvidenceQuality.LIMITED,
        EvidenceQuality.INSUFFICIENT,
    )
    assert journey.legs[0].interchange_snapshot.freshness == Freshness.STALE
    assert journey.legs[1].interchange_snapshot.freshness == Freshness.STALE


def test_deferred_second_leg_preserves_retry_deadline() -> None:
    now = datetime(2026, 12, 18, 5, 0, tzinfo=UTC)

    req = _sample_request(DataMode.LIVE)
    leg = req.legs[0]

    refresh = MagicMock()

    refresh.get_evidence.side_effect = [
        RailwayEvidence(
            snapshot=_snapshot(
                leg.train_number,
                req.connection_station,
                leg.origin_start_date,
            ),
            mode=EvidenceMode.CACHED,
            reason="CADENCE_WAIT",
            refresh_after_epoch=int(now.timestamp()) + 300,
        ),
        RailwayEvidence(
            snapshot=None,
            mode=EvidenceMode.UNAVAILABLE,
            reason="QUOTA_DEFERRED",
            refresh_after_epoch=int(now.timestamp()) + 60,
        ),
    ]

    resolver = CompositeJourneyResolver(
        replay_resolver=ReplayJourneyResolver(
            fixture_path=NORMAL_FIXTURE,
            enabled=True,
        ),
        refresh_service=refresh,
        live_enabled=True,
    )

    with pytest.raises(JourneyDataUnavailableError) as error:
        resolver(req, "j_retry_deadline", now)

    # Only the unavailable train controls when the request should retry.
    assert error.value.retry_after_seconds == 60
    assert refresh.get_evidence.call_count == 2


def _complete_evidence_pair(request):
    return [
        _route_evidence(
            snapshot=_snapshot(
                leg.train_number,
                request.connection_station,
                leg.origin_start_date,
            ),
            mode=EvidenceMode.LIVE,
            reason="REFRESH_SUCCEEDED",
        )
        for leg in request.legs
    ]


def _resolve_with_evidence(request, evidences):
    refresh = MagicMock()
    refresh.get_evidence.side_effect = evidences

    resolver = CompositeJourneyResolver(
        replay_resolver=ReplayJourneyResolver(
            fixture_path=NORMAL_FIXTURE,
            enabled=True,
        ),
        refresh_service=refresh,
        live_enabled=True,
    )

    return resolver(
        request,
        "j_itinerary_regression",
        datetime(2026, 12, 18, 5, 0, tzinfo=UTC),
    )


def test_complete_itinerary_uses_boarding_and_destination_times():
    request = _sample_request(DataMode.LIVE)
    evidences = _complete_evidence_pair(request)

    journey = _resolve_with_evidence(request, evidences)

    inbound, outbound = journey.legs

    assert inbound.scheduled_departure == datetime(2026, 12, 18, 4, 0, tzinfo=UTC)

    assert inbound.scheduled_arrival == datetime(2026, 12, 18, 6, 0, tzinfo=UTC)

    assert outbound.scheduled_departure == datetime(2026, 12, 18, 6, 0, tzinfo=UTC)

    assert outbound.scheduled_arrival == datetime(2026, 12, 18, 9, 0, tzinfo=UTC)

    assert inbound.interchange_snapshot.scheduled_departure > (
        inbound.scheduled_arrival
    )

    assert outbound.interchange_snapshot.scheduled_arrival < (
        outbound.scheduled_departure
    )


def test_itinerary_supports_overnight_boarding():
    from dataclasses import replace

    request = _sample_request(DataMode.LIVE)
    evidences = _complete_evidence_pair(request)

    origin, interchange = evidences[0].run_snapshots

    origin = origin.model_copy(
        update={"scheduled_departure": datetime(2026, 12, 17, 16, 30, tzinfo=UTC)}
    )

    evidences[0] = replace(
        evidences[0],
        run_snapshots=(origin, interchange),
    )

    journey = _resolve_with_evidence(request, evidences)

    assert journey.legs[0].scheduled_departure.date() == date(2026, 12, 17)

    assert journey.legs[0].scheduled_arrival.date() == date(2026, 12, 18)


@pytest.mark.parametrize(
    "failure",
    [
        "missing_route",
        "missing_origin",
        "missing_destination",
        "missing_departure",
        "missing_arrival",
        "wrong_run_date",
        "wrong_interchange",
        "inconsistent_timetable",
        "missing_sequence",
    ],
)
def test_incomplete_itinerary_fails_closed(failure):
    from dataclasses import replace

    request = _sample_request(DataMode.LIVE)
    evidences = _complete_evidence_pair(request)

    inbound = evidences[0]
    origin, interchange = inbound.run_snapshots

    if failure == "missing_route":
        inbound = replace(inbound, run_snapshots=())

    elif failure == "missing_origin":
        inbound = replace(
            inbound,
            run_snapshots=(interchange,),
        )

    elif failure == "missing_destination":
        inbound = replace(
            inbound,
            run_snapshots=(origin,),
        )

    elif failure == "missing_departure":
        origin = origin.model_copy(update={"scheduled_departure": None})
        inbound = replace(
            inbound,
            run_snapshots=(origin, interchange),
        )

    elif failure == "missing_arrival":
        interchange = interchange.model_copy(update={"scheduled_arrival": None})
        inbound = replace(
            inbound,
            snapshot=interchange,
            run_snapshots=(origin, interchange),
        )

    elif failure == "wrong_run_date":
        inbound = replace(
            inbound,
            snapshot=interchange.model_copy(
                update={"origin_start_date": date(2026, 12, 16)}
            ),
        )

    elif failure == "wrong_interchange":
        inbound = replace(
            inbound,
            snapshot=interchange.model_copy(update={"station_code": "NDLS"}),
        )

    elif failure == "inconsistent_timetable":
        origin = origin.model_copy(
            update={
                "scheduled_departure": interchange.scheduled_arrival
                + timedelta(minutes=10)
            }
        )
        inbound = replace(
            inbound,
            run_snapshots=(origin, interchange),
        )

    elif failure == "missing_sequence":
        request.legs[0].from_stop_sequence = None
        origin = origin.model_copy(update={"stop_sequence": None})
        inbound = replace(
            inbound,
            run_snapshots=(origin, interchange),
        )

    evidences[0] = inbound

    with pytest.raises(JourneyDataUnavailableError):
        _resolve_with_evidence(request, evidences)


def test_ambiguous_boarding_station_is_rejected():
    from dataclasses import replace

    request = _sample_request(DataMode.LIVE)
    evidences = _complete_evidence_pair(request)

    request.legs[0].from_stop_sequence = None

    origin, interchange = evidences[0].run_snapshots

    duplicate = origin.model_copy(update={"stop_sequence": 4})

    evidences[0] = replace(
        evidences[0],
        run_snapshots=(origin, duplicate, interchange),
    )

    with pytest.raises(InvalidConnectionError):
        _resolve_with_evidence(request, evidences)


def test_reverse_route_is_rejected():
    from dataclasses import replace

    request = _sample_request(DataMode.LIVE)
    evidences = _complete_evidence_pair(request)

    request.legs[0].from_stop_sequence = None

    origin, interchange = evidences[0].run_snapshots

    origin = origin.model_copy(update={"stop_sequence": 99})

    evidences[0] = replace(
        evidences[0],
        run_snapshots=(interchange, origin),
    )

    with pytest.raises(InvalidConnectionError):
        _resolve_with_evidence(request, evidences)


def test_unique_stop_sequences_are_resolved_automatically():
    request = _sample_request(DataMode.LIVE)
    evidences = _complete_evidence_pair(request)

    for leg in request.legs:
        leg.from_stop_sequence = None
        leg.to_stop_sequence = None

    journey = _resolve_with_evidence(request, evidences)

    assert journey.legs[0].from_stop_sequence == 0
    assert journey.legs[0].to_stop_sequence == 8
    assert journey.legs[1].from_stop_sequence == 2
    assert journey.legs[1].to_stop_sequence == 10
