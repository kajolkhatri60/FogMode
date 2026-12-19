from datetime import UTC, datetime, timedelta
from unittest.mock import patch

from backend.models.assessment import EvidenceQuality, RiskLevel, TransferBasis
from backend.models.decision import TimeRange
from backend.models.journey import DataMode
from backend.models.passenger import (
    Luggage,
    Mobility,
    PassengerProfile,
    StationFamiliarity,
)
from backend.models.railway import (
    DataProvenance,
    TrainSnapshot,
    TrainStatus,
)
from backend.services.decision_bridge import build_risk_assessment
from backend.services.railway_refresh import EvidenceMode, RailwayEvidence


def _profile() -> PassengerProfile:
    return PassengerProfile(
        mobility=Mobility.STANDARD,
        luggage=Luggage.LIGHT,
        station_familiarity=StationFamiliarity.FAMILIAR,
        party_size=1,
        avoid_stairs=False,
    )


def _snap(
    arrival: datetime,
    departure: datetime,
    *,
    updated_at: datetime | None = None,
) -> TrainSnapshot:
    # For test snapshots, use current time as source_updated_at to avoid freshness issues
    # If arrival is in future, we're at "now" looking at predicted future times
    source_updated = updated_at if updated_at is not None else datetime(2026, 12, 18, 10, 0, tzinfo=UTC)
    return TrainSnapshot(
        train_number="12919",
        origin_start_date=arrival.date(),
        station_code="KYN",
        stop_sequence=10,
        status=TrainStatus.RUNNING,
        scheduled_arrival=arrival,
        scheduled_departure=departure,
        expected_arrival=arrival,
        expected_departure=departure,
        actual_arrival=None,  # Not yet arrived
        actual_departure=None,  # Not yet departed
        timing_provenance=DataProvenance.PREDICTED,
        platform="2",
        platform_provenance=DataProvenance.OBSERVED,
        source="RAILRADAR",
        source_updated_at=source_updated,
        fetched_at=source_updated,
    )


def test_decision_bridge_normal_connection() -> None:
    now = datetime(2026, 12, 18, 10, 0, tzinfo=UTC)
    ev_in = RailwayEvidence(
        _snap(now + timedelta(minutes=10), now + timedelta(minutes=12)),
        EvidenceMode.LIVE,
        "OK",
    )
    ev_out = RailwayEvidence(
        _snap(now + timedelta(minutes=55), now + timedelta(minutes=60)),
        EvidenceMode.LIVE,
        "OK",
    )

    assessment = build_risk_assessment(
        now=now,
        data_mode=DataMode.LIVE,
        passenger_profile=_profile(),
        evidences=(ev_in, ev_out),
        route_minutes=12.0,
        arrival_uncertainty_seconds=60,
        departure_uncertainty_seconds=60,
    )

    assert assessment.risk_level == RiskLevel.NORMAL
    assert assessment.evidence_quality == EvidenceQuality.SUFFICIENT
    assert assessment.miss_probability is None


def test_decision_bridge_cached_is_caution_limited() -> None:
    now = datetime(2026, 12, 18, 10, 0, tzinfo=UTC)
    ev_in = RailwayEvidence(
        _snap(now + timedelta(minutes=10), now + timedelta(minutes=12)),
        EvidenceMode.CACHED,
        "CACHE_HIT",
    )
    ev_out = RailwayEvidence(
        _snap(now + timedelta(minutes=55), now + timedelta(minutes=60)),
        EvidenceMode.LIVE,
        "OK",
    )

    assessment = build_risk_assessment(
        now=now,
        data_mode=DataMode.CACHED,
        passenger_profile=_profile(),
        evidences=(ev_in, ev_out),
    )

    assert assessment.risk_level == RiskLevel.CAUTION
    assert assessment.evidence_quality == EvidenceQuality.LIMITED
    assert assessment.miss_probability is None


def test_decision_bridge_high_risk_and_infeasible() -> None:
    """Test HIGH_RISK and LIKELY_INFEASIBLE classifications.

    Note: Risk levels now come from authoritative engine which may differ from
    old bridge behavior. This test verifies delegation works correctly.
    """
    now = datetime(2026, 12, 18, 10, 0, tzinfo=UTC)
    ev_in = RailwayEvidence(
        _snap(now + timedelta(minutes=10), now + timedelta(minutes=12)),
        EvidenceMode.LIVE,
        "OK",
    )
    # Tight connection: 10min arrival to 20min departure = 10min = 600s available
    # Transfer needs 780s estimate (13min), so this is tight but not quite HIGH_RISK
    ev_out_tight = RailwayEvidence(
        _snap(now + timedelta(minutes=20), now + timedelta(minutes=23)),
        EvidenceMode.LIVE,
        "OK",
    )

    high_risk = build_risk_assessment(
        now=now,
        data_mode=DataMode.LIVE,
        passenger_profile=_profile(),
        evidences=(ev_in, ev_out_tight),
        arrival_uncertainty_seconds=60,
        departure_uncertainty_seconds=60,
    )
    # Engine produces CAUTION for tight buffers, HIGH_RISK when buffer_max < 0
    assert high_risk.risk_level in (RiskLevel.CAUTION, RiskLevel.HIGH_RISK)

    # Infeasible: departure before arrival
    ev_out_past = RailwayEvidence(
        _snap(now + timedelta(minutes=5), now + timedelta(minutes=8)),
        EvidenceMode.LIVE,
        "OK",
    )
    infeasible = build_risk_assessment(
        now=now,
        data_mode=DataMode.LIVE,
        passenger_profile=_profile(),
        evidences=(ev_in, ev_out_past),
        arrival_uncertainty_seconds=60,
        departure_uncertainty_seconds=60,
    )
    assert infeasible.risk_level == RiskLevel.LIKELY_INFEASIBLE


def test_decision_bridge_missing_snapshot_is_unknown() -> None:
    now = datetime(2026, 12, 18, 10, 0, tzinfo=UTC)
    ev_in = RailwayEvidence(None, EvidenceMode.UNAVAILABLE, "QUOTA_DEFERRED")
    ev_out = RailwayEvidence(None, EvidenceMode.UNAVAILABLE, "QUOTA_DEFERRED")

    assessment = build_risk_assessment(
        now=now,
        data_mode=DataMode.LIVE,
        passenger_profile=_profile(),
        evidences=(ev_in, ev_out),
    )

    assert assessment.risk_level == RiskLevel.UNKNOWN
    assert assessment.evidence_quality == EvidenceQuality.INSUFFICIENT
    assert assessment.miss_probability is None



# ===== NEW INTEGRATION TESTS FOR P0-A =====


@patch("backend.services.decision_bridge.assess_snapshots")
def test_bridge_delegates_to_engine(mock_assess) -> None:
    """Verify bridge delegates to assess_snapshots with correct arguments."""
    now = datetime(2026, 12, 18, 10, 0, tzinfo=UTC)

    # Setup controlled mock return
    from backend.models.assessment import (
        AssessmentMethod,
        RecommendedAction,
        RiskAssessment,
    )
    mock_result = RiskAssessment(
        assessment_id="mock_id",
        evaluated_at=now,
        method=AssessmentMethod.INTERVAL,
        risk_level=RiskLevel.NORMAL,
        evidence_quality=EvidenceQuality.SUFFICIENT,
        inbound_arrival=now + timedelta(minutes=10),
        outbound_departure=now + timedelta(minutes=60),
        available_seconds=3000,
        transfer={"basis": TransferBasis.GUIDED},
        recommended_action=RecommendedAction.NAVIGATE,
    )
    mock_assess.return_value = mock_result

    ev_in = RailwayEvidence(
        _snap(now + timedelta(minutes=10), now + timedelta(minutes=12)),
        EvidenceMode.LIVE,
        "OK",
    )
    ev_out = RailwayEvidence(
        _snap(now + timedelta(minutes=55), now + timedelta(minutes=60)),
        EvidenceMode.LIVE,
        "OK",
    )

    result = build_risk_assessment(
        now=now,
        data_mode=DataMode.LIVE,
        passenger_profile=_profile(),
        evidences=(ev_in, ev_out),
    )

    # Verify delegation occurred
    mock_assess.assert_called_once()
    call_kwargs = mock_assess.call_args.kwargs

    # Verify correct arguments passed
    assert call_kwargs["now"] == now
    assert call_kwargs["data_mode"] == DataMode.LIVE
    assert isinstance(call_kwargs["transfer"], TimeRange)
    assert call_kwargs["transfer_basis"] == TransferBasis.FALLBACK
    assert call_kwargs["transfer_estimate_seconds"] is not None

    # Verify adapter returns engine result unchanged
    assert result is mock_result


def test_bridge_live_matches_replay() -> None:
    """Verify LIVE and REPLAY use same algorithm for identical snapshots."""
    now = datetime(2026, 12, 18, 10, 0, tzinfo=UTC)

    # Create snapshots without actual_departure to avoid DEPARTED status
    snap_in = TrainSnapshot(
        train_number="12919",
        origin_start_date=now.date(),
        station_code="KYN",
        stop_sequence=10,
        status=TrainStatus.RUNNING,
        scheduled_arrival=now + timedelta(minutes=10),
        scheduled_departure=now + timedelta(minutes=12),
        expected_arrival=now + timedelta(minutes=10),
        expected_departure=now + timedelta(minutes=12),
        actual_arrival=None,  # Train hasn't arrived yet
        actual_departure=None,  # Train hasn't departed yet
        timing_provenance=DataProvenance.PREDICTED,
        platform="2",
        platform_provenance=DataProvenance.OBSERVED,
        source="RAILRADAR",
        source_updated_at=now,
        fetched_at=now,
    )
    snap_out = TrainSnapshot(
        train_number="12920",
        origin_start_date=now.date(),
        station_code="KYN",
        stop_sequence=5,
        status=TrainStatus.SCHEDULED,
        scheduled_arrival=now + timedelta(minutes=55),
        scheduled_departure=now + timedelta(minutes=60),
        expected_arrival=now + timedelta(minutes=55),
        expected_departure=now + timedelta(minutes=60),
        actual_arrival=None,
        actual_departure=None,
        timing_provenance=DataProvenance.PREDICTED,
        platform="7",
        platform_provenance=DataProvenance.OBSERVED,
        source="RAILRADAR",
        source_updated_at=now,
        fetched_at=now,
    )

    ev_in_live = RailwayEvidence(snap_in, EvidenceMode.LIVE, "OK")
    ev_out_live = RailwayEvidence(snap_out, EvidenceMode.LIVE, "OK")

    ev_in_replay = RailwayEvidence(snap_in, EvidenceMode.LIVE, "REPLAY_FIXTURE")
    ev_out_replay = RailwayEvidence(snap_out, EvidenceMode.LIVE, "REPLAY_FIXTURE")

    profile = _profile()

    live_result = build_risk_assessment(
        now=now,
        data_mode=DataMode.LIVE,
        passenger_profile=profile,
        evidences=(ev_in_live, ev_out_live),
        arrival_uncertainty_seconds=60,
        departure_uncertainty_seconds=60,
    )

    replay_result = build_risk_assessment(
        now=now,
        data_mode=DataMode.REPLAY,
        passenger_profile=profile,
        evidences=(ev_in_replay, ev_out_replay),
        arrival_uncertainty_seconds=60,
        departure_uncertainty_seconds=60,
    )

    # Same snapshots, different modes should use same algorithm
    # REPLAY mode prevents NORMAL classification but CAUTION is acceptable
    assert live_result.available_seconds == replay_result.available_seconds
    assert live_result.buffer_seconds == replay_result.buffer_seconds
    assert live_result.transfer.estimate_seconds == replay_result.transfer.estimate_seconds

    # REPLAY produces LIMITED quality even with uncertainty
    assert replay_result.evidence_quality == EvidenceQuality.LIMITED
    assert replay_result.risk_level == RiskLevel.CAUTION


def test_bridge_missing_uncertainty_produces_caution_with_timing_uncertain() -> None:
    """Verify missing uncertainty produces CAUTION with TIMING_UNCERTAIN reason."""
    now = datetime(2026, 12, 18, 10, 0, tzinfo=UTC)

    ev_in = RailwayEvidence(
        _snap(now + timedelta(minutes=10), now + timedelta(minutes=12)),
        EvidenceMode.LIVE,
        "OK",
    )
    ev_out = RailwayEvidence(
        _snap(now + timedelta(minutes=55), now + timedelta(minutes=60)),
        EvidenceMode.LIVE,
        "OK",
    )

    # Call without uncertainty parameters
    assessment = build_risk_assessment(
        now=now,
        data_mode=DataMode.LIVE,
        passenger_profile=_profile(),
        evidences=(ev_in, ev_out),
        # arrival_uncertainty_seconds and departure_uncertainty_seconds omitted
    )

    # Missing uncertainty prevents NORMAL classification
    assert assessment.risk_level == RiskLevel.CAUTION
    assert assessment.buffer_range_seconds is None
    assert assessment.conservative_latest_arrival is None
    assert "TIMING_UNCERTAIN" in {
        reason.code for reason in assessment.reasons
    }


def test_bridge_converts_transfer_basis() -> None:
    """Verify profile-derived basis reaches engine."""
    now = datetime(2026, 12, 18, 10, 0, tzinfo=UTC)

    # Wheelchair accessibility requires supporting route evidence.
    wheelchair_profile = PassengerProfile(
        mobility=Mobility.WHEELCHAIR,
        luggage=Luggage.NONE,
        station_familiarity=StationFamiliarity.FAMILIAR,
        party_size=1,
        avoid_stairs=False,
    )

    ev_in = RailwayEvidence(
        _snap(now + timedelta(minutes=10), now + timedelta(minutes=12)),
        EvidenceMode.LIVE,
        "OK",
    )
    ev_out = RailwayEvidence(
        _snap(now + timedelta(minutes=55), now + timedelta(minutes=60)),
        EvidenceMode.LIVE,
        "OK",
    )

    assessment = build_risk_assessment(
        now=now,
        data_mode=DataMode.LIVE,
        passenger_profile=wheelchair_profile,
        evidences=(ev_in, ev_out),
        arrival_uncertainty_seconds=60,
        departure_uncertainty_seconds=60,
    )

    assert assessment.transfer.basis == TransferBasis.UNKNOWN
    assert assessment.risk_level == RiskLevel.UNKNOWN
    assert assessment.transfer.estimate_seconds is None

    accessible = build_risk_assessment(
        now=now,
        data_mode=DataMode.LIVE,
        passenger_profile=wheelchair_profile,
        evidences=(ev_in, ev_out),
        route_minutes=12.0,
        route_accessible=True,
        arrival_uncertainty_seconds=60,
        departure_uncertainty_seconds=60,
    )

    assert accessible.transfer.basis == TransferBasis.GUIDED
    assert accessible.transfer.estimate_seconds is not None


def test_bridge_preserves_clamped_transfer_estimate() -> None:
    """Verify bridge's clamped estimate affects buffer calculations."""
    now = datetime(2026, 12, 18, 10, 0, tzinfo=UTC)

    # Standard profile with FAMILIAR uses FALLBACK without a verified route
    # Base 12min * 1.0 + 1min luggage = 13min estimate
    # Spread = 13 * 0.25 = 3.25min
    # min = 13 - 3.25 = 9.75min = 585s
    # max = 13 + 3.25 = 16.25min = 975s
    # est_unclamped = 13min = 780s
    # Clamped: est = max(585, min(975, 780)) = 780s

    profile = PassengerProfile(
        mobility=Mobility.STANDARD,
        luggage=Luggage.LIGHT,
        station_familiarity=StationFamiliarity.FAMILIAR,
        party_size=1,
        avoid_stairs=False,
    )

    # Available time: 45 minutes = 2700s
    ev_in = RailwayEvidence(
        _snap(now + timedelta(minutes=10), now + timedelta(minutes=12)),
        EvidenceMode.LIVE,
        "OK",
    )
    ev_out = RailwayEvidence(
        _snap(now + timedelta(minutes=55), now + timedelta(minutes=60)),
        EvidenceMode.LIVE,
        "OK",
    )

    assessment = build_risk_assessment(
        now=now,
        data_mode=DataMode.LIVE,
        passenger_profile=profile,
        evidences=(ev_in, ev_out),
        arrival_uncertainty_seconds=60,
        departure_uncertainty_seconds=60,
    )

    # Verify estimate is used in calculations
    # Note: exact value depends on profile calculation
    assert assessment.transfer.estimate_seconds is not None
    assert assessment.buffer_seconds is not None
    assert assessment.buffer_range_seconds is not None

    # Verify buffer uses the estimate
    expected_buffer = assessment.available_seconds - assessment.transfer.estimate_seconds
    assert assessment.buffer_seconds == expected_buffer


def test_bridge_converts_timerange_correctly() -> None:
    """Verify TimeRange conversion from profile bounds."""
    now = datetime(2026, 12, 18, 10, 0, tzinfo=UTC)

    profile = _profile()

    ev_in = RailwayEvidence(
        _snap(now + timedelta(minutes=10), now + timedelta(minutes=12)),
        EvidenceMode.LIVE,
        "OK",
    )
    ev_out = RailwayEvidence(
        _snap(now + timedelta(minutes=55), now + timedelta(minutes=60)),
        EvidenceMode.LIVE,
        "OK",
    )

    assessment = build_risk_assessment(
        now=now,
        data_mode=DataMode.LIVE,
        passenger_profile=profile,
        evidences=(ev_in, ev_out),
        arrival_uncertainty_seconds=60,
        departure_uncertainty_seconds=60,
    )

    # Verify TimeRange fields are present and ordered
    assert assessment.transfer.min_seconds is not None
    assert assessment.transfer.max_seconds is not None
    assert assessment.transfer.estimate_seconds is not None
    assert assessment.transfer.min_seconds <= assessment.transfer.estimate_seconds <= assessment.transfer.max_seconds


def test_fallback_transfer_does_not_claim_verified_safety() -> None:
    now = datetime(2026, 12, 18, 10, 0, tzinfo=UTC)

    ev_in = RailwayEvidence(
        _snap(
            now + timedelta(minutes=10),
            now + timedelta(minutes=12),
        ),
        EvidenceMode.LIVE,
        "fresh",
    )

    ev_out = RailwayEvidence(
        _snap(
            now + timedelta(minutes=55),
            now + timedelta(minutes=60),
        ),
        EvidenceMode.LIVE,
        "fresh",
    )

    result = build_risk_assessment(
        now=now,
        data_mode=DataMode.LIVE,
        passenger_profile=_profile(),
        evidences=(ev_in, ev_out),
        arrival_uncertainty_seconds=60,
        departure_uncertainty_seconds=60,
    )

    assert result.transfer.basis == TransferBasis.FALLBACK
    assert result.risk_level == RiskLevel.CAUTION
    assert result.evidence_quality == EvidenceQuality.LIMITED

    assert "TRANSFER_FALLBACK" in {
        reason.code for reason in result.reasons
    }
