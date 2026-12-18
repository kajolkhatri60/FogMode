from datetime import UTC, datetime, timedelta

from backend.models.assessment import EvidenceQuality, RiskLevel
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
        actual_arrival=arrival,
        actual_departure=departure,
        timing_provenance=DataProvenance.OBSERVED,
        platform="2",
        platform_provenance=DataProvenance.OBSERVED,
        source="RAILRADAR",
        source_updated_at=updated_at or arrival,
        fetched_at=arrival,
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
    now = datetime(2026, 12, 18, 10, 0, tzinfo=UTC)
    ev_in = RailwayEvidence(
        _snap(now + timedelta(minutes=10), now + timedelta(minutes=12)),
        EvidenceMode.LIVE,
        "OK",
    )
    ev_out_tight = RailwayEvidence(
        _snap(now + timedelta(minutes=22), now + timedelta(minutes=25)),
        EvidenceMode.LIVE,
        "OK",
    )

    high_risk = build_risk_assessment(
        now=now,
        data_mode=DataMode.LIVE,
        passenger_profile=_profile(),
        evidences=(ev_in, ev_out_tight),
    )
    assert high_risk.risk_level == RiskLevel.HIGH_RISK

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
