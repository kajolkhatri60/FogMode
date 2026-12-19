import unittest
from datetime import UTC, date, datetime, timedelta

from backend.models.assessment import (
    AssessmentMethod,
    EvidenceQuality,
    RecommendedAction,
    RiskAssessment,
    RiskLevel,
    TransferBasis,
    TransferEstimate,
)
from backend.models.decision import TimeRange
from backend.models.journey import DataMode
from backend.models.railway import (
    DataProvenance,
    Freshness,
    TrainSnapshot,
    TrainStatus,
)
from backend.risk_engine.alerts import evaluate_alert
from backend.risk_engine.assessment import assess_connection, assess_snapshots

NOW = datetime(2026, 12, 18, 10, tzinfo=UTC)


def snapshot(
    train,
    *,
    status=TrainStatus.RUNNING,
    arrival=None,
    departure=None,
    actual_arrival=None,
    actual_departure=None,
    provenance=DataProvenance.PREDICTED,
    updated=NOW,
    freshness=Freshness.FRESH,
    source="RAILRADAR",
):
    return TrainSnapshot(
        train_number=train,
        origin_start_date=date(2026, 12, 18),
        station_code="KYN",
        stop_sequence=4,
        expected_arrival=arrival,
        expected_departure=departure,
        actual_arrival=actual_arrival,
        actual_departure=actual_departure,
        status=status,
        timing_provenance=provenance,
        source=source,
        source_updated_at=updated,
        fetched_at=NOW,
        freshness=freshness,
    )


class SharedModelAndRiskTests(unittest.TestCase):
    def test_api_assessment_shape_and_units(self):
        inbound = snapshot("001", arrival=NOW + timedelta(minutes=30))
        outbound = snapshot("002", departure=NOW + timedelta(minutes=60))
        result = assess_connection(
            inbound,
            outbound,
            transfer=TimeRange(5, 10),
            now=NOW,
            arrival_uncertainty_seconds=60,
            departure_uncertainty_seconds=60,
            transfer_basis=TransferBasis.GUIDED,
        )
        self.assertIsInstance(result, RiskAssessment)
        payload = result.model_dump(mode="json")
        self.assertEqual(payload["method"], "INTERVAL")
        self.assertIn("risk_level", payload)
        self.assertIn("buffer_range_seconds", payload)
        self.assertNotIn("status", payload)
        self.assertEqual(payload["miss_probability"], None)
        self.assertEqual(payload["transfer"]["basis"], "GUIDED")

    def test_missing_uncertainty_caps_risk_at_caution(self):
        a = snapshot("001", arrival=NOW + timedelta(minutes=10))
        d = snapshot("002", departure=NOW + timedelta(minutes=90))
        result = assess_snapshots(a, d, transfer=TimeRange(5, 10), now=NOW)
        self.assertEqual(result.risk_level, "CAUTION")
        self.assertIsNone(result.miss_probability)
        self.assertEqual(result.recommended_action, "REVIEW_RESCUE")

    def test_missing_time_or_transfer_is_unknown(self):
        a = snapshot("001")
        d = snapshot("002", departure=NOW + timedelta(minutes=30))
        self.assertEqual(
            assess_snapshots(a, d, transfer=TimeRange(3, 6), now=NOW).risk_level,
            "UNKNOWN",
        )
        a = snapshot("001", arrival=NOW + timedelta(minutes=10))
        self.assertEqual(
            assess_snapshots(a, d, transfer=None, now=NOW).risk_level, "UNKNOWN"
        )

    def test_departure_before_arrival_is_infeasible_even_when_transfer_is_unknown(self):
        a = snapshot("001", arrival=NOW + timedelta(minutes=40))
        d = snapshot("002", departure=NOW + timedelta(minutes=30))
        result = assess_snapshots(a, d, transfer=None, now=NOW)
        self.assertEqual(result.risk_level, "LIKELY_INFEASIBLE")
        self.assertEqual(result.available_seconds, -600)

    def test_stale_and_future_observations_are_unknown(self):
        a = snapshot(
            "001",
            arrival=NOW + timedelta(minutes=20),
            updated=NOW - timedelta(minutes=11),
        )
        d = snapshot("002", departure=NOW + timedelta(minutes=60))
        self.assertEqual(
            assess_snapshots(a, d, transfer=TimeRange(2, 5), now=NOW).risk_level,
            "UNKNOWN",
        )
        future = snapshot(
            "001",
            arrival=NOW + timedelta(minutes=20),
            updated=NOW + timedelta(minutes=5),
        )
        self.assertEqual(
            assess_snapshots(future, d, transfer=TimeRange(2, 5), now=NOW).risk_level,
            "UNKNOWN",
        )

    def test_cancellation_and_departed_connection_override_positive_buffer(self):
        a = snapshot(
            "001", status=TrainStatus.RUNNING, arrival=NOW + timedelta(minutes=20)
        )
        cancelled = snapshot(
            "002", status=TrainStatus.CANCELLED, departure=NOW + timedelta(minutes=70)
        )
        departed = snapshot(
            "002",
            status=TrainStatus.DEPARTED,
            departure=NOW - timedelta(minutes=1),
            actual_departure=NOW - timedelta(minutes=1),
        )
        for out in (cancelled, departed):
            result = assess_snapshots(
                a,
                out,
                transfer=TimeRange(2, 5),
                now=NOW,
                arrival_uncertainty_seconds=30,
                departure_uncertainty_seconds=30,
            )
            self.assertEqual(result.risk_level, "LIKELY_INFEASIBLE")
            self.assertEqual(result.recommended_action, "CHECK_PLAN_B")

    def test_expected_time_in_past_without_actual_event_is_unknown(self):
        a = snapshot("001", arrival=NOW - timedelta(minutes=2))
        d = snapshot("002", departure=NOW + timedelta(minutes=30))
        self.assertEqual(
            assess_snapshots(a, d, transfer=TimeRange(2, 5), now=NOW).risk_level,
            "UNKNOWN",
        )

    def test_timetable_data_is_limited_never_normal(self):
        a = snapshot(
            "001",
            status=TrainStatus.SCHEDULED,
            arrival=NOW + timedelta(minutes=20),
            provenance=DataProvenance.SCHEDULED,
            updated=None,
            freshness=Freshness.UNKNOWN,
            source="TIMETABLE",
        )
        d = snapshot(
            "002",
            status=TrainStatus.SCHEDULED,
            departure=NOW + timedelta(minutes=90),
            provenance=DataProvenance.SCHEDULED,
            updated=None,
            freshness=Freshness.UNKNOWN,
            source="TIMETABLE",
        )
        result = assess_snapshots(
            a,
            d,
            transfer=TimeRange(2, 5),
            now=NOW,
            data_mode=DataMode.CACHED,
            arrival_uncertainty_seconds=0,
            departure_uncertainty_seconds=0,
        )
        self.assertEqual(result.risk_level, "CAUTION")
        self.assertEqual(result.evidence_quality, "LIMITED")

    def test_cached_data_is_never_classified_normal(self):
        a = snapshot("001", arrival=NOW + timedelta(minutes=20))
        d = snapshot("002", departure=NOW + timedelta(minutes=60))
        result = assess_snapshots(
            a,
            d,
            transfer=TimeRange(1, 2),
            now=NOW,
            data_mode="CACHED",
            arrival_uncertainty_seconds=0,
            departure_uncertainty_seconds=0,
        )
        self.assertEqual(result.risk_level, "CAUTION")
        self.assertEqual(result.evidence_quality, "LIMITED")

    def test_unknown_timing_provenance_is_unknown(self):
        a = snapshot(
            "001",
            arrival=NOW + timedelta(minutes=20),
            provenance=DataProvenance.UNKNOWN,
        )
        d = snapshot("002", departure=NOW + timedelta(minutes=60))
        self.assertEqual(
            assess_snapshots(a, d, transfer=TimeRange(1, 2), now=NOW).risk_level,
            "UNKNOWN",
        )

    def test_timezone_naive_snapshot_rejected(self):
        with self.assertRaises(ValueError):
            snapshot("001", arrival=datetime(2026, 12, 18, 10))

    def test_alert_dedupes_same_state_and_escalates(self):
        safe = RiskAssessment(
            assessment_id="a1",
            evaluated_at=NOW,
            transfer=TransferEstimate(),
            method=AssessmentMethod.INTERVAL,
            risk_level=RiskLevel.NORMAL,
            evidence_quality=EvidenceQuality.SUFFICIENT,
            recommended_action=RecommendedAction.NONE,
        )
        risk = RiskAssessment(
            assessment_id="a2",
            evaluated_at=NOW,
            transfer=TransferEstimate(),
            method=AssessmentMethod.INTERVAL,
            risk_level=RiskLevel.CAUTION,
            evidence_quality=EvidenceQuality.LIMITED,
            recommended_action=RecommendedAction.REVIEW_RESCUE,
        )
        self.assertFalse(evaluate_alert(safe, previous_state="NORMAL").send)
        self.assertTrue(evaluate_alert(risk, previous_state="NORMAL").send)

    def test_different_interchange_returns_unknown(self):
        a = snapshot("001", arrival=NOW + timedelta(minutes=20))
        d = snapshot("002", departure=NOW + timedelta(minutes=90))
        d = d.model_copy(update={"station_code": "PUNE"})

        result = assess_snapshots(
            a,
            d,
            transfer=TimeRange(3, 6),
            now=NOW,
        )

        self.assertEqual(result.risk_level, RiskLevel.UNKNOWN)
        self.assertEqual(result.reasons[0].code, "TRANSFER_UNKNOWN")


    def test_predicted_shortfall_without_uncertainty(self):
        inbound = snapshot(
            "001",
            arrival=NOW + timedelta(minutes=20),
        )

        outbound = snapshot(
            "002",
            departure=NOW + timedelta(minutes=22),
        )

        result = assess_snapshots(
            inbound,
            outbound,
            transfer=TimeRange(5, 10),
            now=NOW,
        )

        self.assertEqual(result.risk_level, RiskLevel.HIGH_RISK)
        self.assertEqual(
            result.evidence_quality,
            EvidenceQuality.LIMITED,
        )
        self.assertEqual(result.buffer_seconds, -330)
        self.assertEqual(
            result.recommended_action,
            "CHECK_PLAN_B",
        )
        self.assertIsNone(result.miss_probability)
        self.assertIsNone(result.buffer_range_seconds)
        self.assertIsNone(result.conservative_latest_arrival)

        self.assertIn(
            "PREDICTED_TRANSFER_SHORTFALL",
            {reason.code for reason in result.reasons},
        )

    def test_missing_uncertainty_does_not_fabricate_bounds(self):
        inbound = snapshot(
            "001",
            arrival=NOW + timedelta(minutes=20),
        )

        outbound = snapshot(
            "002",
            departure=NOW + timedelta(minutes=90),
        )

        result = assess_snapshots(
            inbound,
            outbound,
            transfer=TimeRange(5, 10),
            now=NOW,
        )

        self.assertEqual(result.risk_level, RiskLevel.CAUTION)
        self.assertIsNone(result.buffer_range_seconds)
        self.assertIsNone(result.conservative_latest_arrival)
        self.assertIsNone(result.miss_probability)

    def test_calibrated_buffer_range_and_deadline(self):
        inbound = snapshot(
            "001",
            arrival=NOW + timedelta(minutes=20),
        )

        outbound = snapshot(
            "002",
            departure=NOW + timedelta(minutes=30),
        )

        result = assess_snapshots(
            inbound,
            outbound,
            transfer=TimeRange(12, 14),
            now=NOW,
            arrival_uncertainty_seconds=30,
            departure_uncertainty_seconds=30,
        )

        self.assertEqual(result.risk_level, RiskLevel.HIGH_RISK)
        self.assertEqual(result.buffer_range_seconds.min, -300)
        self.assertEqual(result.buffer_range_seconds.max, -60)

        self.assertEqual(
            result.conservative_latest_arrival,
            NOW + timedelta(minutes=15, seconds=30),
        )
