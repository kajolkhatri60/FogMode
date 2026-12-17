import pytest
from pydantic import ValidationError

from backend.models.assessment import (
    AssessmentMethod,
    BufferRange,
    EvidenceQuality,
    RiskAssessment,
    RiskLevel,
    TransferEstimate,
)


@pytest.fixture
def assessment_payload():
    return {
        "assessment_id": "a_demo_001",
        "evaluated_at": "2026-12-18T04:45:00Z",
        "method": "INTERVAL",
        "risk_level": "HIGH_RISK",
        "miss_probability": None,
        "evidence_quality": "LIMITED",
        "inbound_arrival": "2026-12-18T05:03:00Z",
        "outbound_departure": "2026-12-18T05:15:00Z",
        "available_seconds": 720,
        "transfer": {
            "estimate_seconds": 660,
            "min_seconds": 540,
            "max_seconds": 840,
            "basis": "GUIDED",
            "route_id": "route_demo_01",
        },
        "buffer_seconds": 60,
        "buffer_range_seconds": {
            "min": -540,
            "max": 360,
        },
        "latest_feasible_arrival": "2026-12-18T05:04:00Z",
        "conservative_latest_arrival": "2026-12-18T05:01:00Z",
        "reasons": [
            {
                "code": "SHORT_TRANSFER_BUFFER",
                "message": "Only one minute of estimated spare time.",
            }
        ],
        "recommended_action": "REVIEW_RESCUE",
    }


def test_valid_risk_assessment(assessment_payload):
    result = RiskAssessment(**assessment_payload)

    assert result.risk_level == RiskLevel.HIGH_RISK
    assert result.available_seconds == 720
    assert result.transfer.estimate_seconds == 660
    assert result.buffer_seconds == 60
    assert result.miss_probability is None


def test_negative_buffer_is_valid(assessment_payload):
    assessment_payload["available_seconds"] = 600
    assessment_payload["outbound_departure"] = "2026-12-18T05:13:00Z"
    assessment_payload["buffer_seconds"] = -60

    result = RiskAssessment(**assessment_payload)

    assert result.buffer_seconds == -60


def test_zero_buffer_is_valid(assessment_payload):
    assessment_payload["available_seconds"] = 660
    assessment_payload["outbound_departure"] = "2026-12-18T05:14:00Z"
    assessment_payload["buffer_seconds"] = 0

    result = RiskAssessment(**assessment_payload)

    assert result.buffer_seconds == 0


def test_negative_available_time_is_valid(assessment_payload):
    assessment_payload["available_seconds"] = -120
    assessment_payload["outbound_departure"] = "2026-12-18T05:01:00Z"
    assessment_payload["buffer_seconds"] = -780

    result = RiskAssessment(**assessment_payload)

    assert result.available_seconds == -120
    assert result.buffer_seconds == -780


def test_rejects_inconsistent_buffer(assessment_payload):
    assessment_payload["buffer_seconds"] = 300

    with pytest.raises(ValidationError, match="Connection buffer"):
        RiskAssessment(**assessment_payload)


def test_accepts_unknown_assessment():
    result = RiskAssessment(
        assessment_id="a_unknown",
        evaluated_at="2026-12-18T04:45:00Z",
        method="INSUFFICIENT_DATA",
        risk_level="UNKNOWN",
        evidence_quality="INSUFFICIENT",
        transfer={"basis": "UNKNOWN"},
        recommended_action="VERIFY_INFORMATION",
    )

    assert result.method == AssessmentMethod.INSUFFICIENT_DATA
    assert result.risk_level == RiskLevel.UNKNOWN
    assert result.evidence_quality == EvidenceQuality.INSUFFICIENT
    assert result.available_seconds is None
    assert result.buffer_seconds is None
    assert result.miss_probability is None


def test_insufficient_data_cannot_claim_normal_risk(assessment_payload):
    assessment_payload["method"] = "INSUFFICIENT_DATA"
    assessment_payload["risk_level"] = "NORMAL"

    with pytest.raises(ValidationError, match="Insufficient data"):
        RiskAssessment(**assessment_payload)


def test_interval_assessment_cannot_claim_probability(assessment_payload):
    assessment_payload["miss_probability"] = 0.75

    with pytest.raises(ValidationError, match="empirical assessment"):
        RiskAssessment(**assessment_payload)


@pytest.mark.parametrize("probability", [0.0, 0.65, 1.0])
def test_valid_empirical_probability(assessment_payload, probability):
    assessment_payload["method"] = "EMPIRICAL_MONTE_CARLO"
    assessment_payload["miss_probability"] = probability

    result = RiskAssessment(**assessment_payload)

    assert result.miss_probability == probability


@pytest.mark.parametrize("probability", [
    -0.1,
    1.1,
    75,
    float("inf"),
    float("-inf"),
    float("nan"),
    "0.75",
])
def test_rejects_invalid_probability(assessment_payload, probability):
    assessment_payload["method"] = "EMPIRICAL_MONTE_CARLO"
    assessment_payload["miss_probability"] = probability

    with pytest.raises(ValidationError):
        RiskAssessment(**assessment_payload)


def test_unknown_risk_cannot_claim_probability(assessment_payload):
    assessment_payload["method"] = "EMPIRICAL_MONTE_CARLO"
    assessment_payload["risk_level"] = "UNKNOWN"
    assessment_payload["miss_probability"] = 0.75

    with pytest.raises(ValidationError, match="Unknown risk"):
        RiskAssessment(**assessment_payload)


def test_valid_buffer_range():
    result = BufferRange(min=-540, max=360)

    assert result.min == -540
    assert result.max == 360


def test_rejects_reversed_buffer_range():
    with pytest.raises(ValidationError, match="Minimum buffer"):
        BufferRange(min=360, max=-540)


def test_equal_buffer_bounds_are_valid():
    result = BufferRange(min=60, max=60)

    assert result.min == result.max


def test_valid_transfer_estimate():
    result = TransferEstimate(
        estimate_seconds=660,
        min_seconds=540,
        max_seconds=840,
        basis="GUIDED",
    )

    assert result.min_seconds <= result.estimate_seconds
    assert result.estimate_seconds <= result.max_seconds


@pytest.mark.parametrize("field", [
    "estimate_seconds",
    "min_seconds",
    "max_seconds",
])
def test_rejects_negative_transfer_duration(field):
    with pytest.raises(ValidationError):
        TransferEstimate(**{field: -1})


@pytest.mark.parametrize("estimate", [500, 900])
def test_rejects_estimate_outside_range(estimate):
    with pytest.raises(ValidationError, match="within transfer range"):
        TransferEstimate(
            estimate_seconds=estimate,
            min_seconds=540,
            max_seconds=840,
        )


def test_rejects_reversed_transfer_range():
    with pytest.raises(ValidationError, match="Invalid transfer"):
        TransferEstimate(
            min_seconds=840,
            max_seconds=540,
        )


@pytest.mark.parametrize("bounds", [
    {"min_seconds": 540},
    {"max_seconds": 840},
])
def test_rejects_incomplete_transfer_bounds(bounds):
    with pytest.raises(ValidationError, match="Both transfer bounds"):
        TransferEstimate(**bounds)


def test_accepts_unknown_transfer_duration():
    result = TransferEstimate(basis="UNKNOWN")

    assert result.estimate_seconds is None
    assert result.min_seconds is None
    assert result.max_seconds is None


@pytest.mark.parametrize("field", [
    "risk_level",
    "method",
    "evidence_quality",
    "recommended_action",
])
def test_rejects_invalid_assessment_enum(assessment_payload, field):
    assessment_payload[field] = "INVALID"

    with pytest.raises(ValidationError):
        RiskAssessment(**assessment_payload)


def test_rejects_invalid_reason(assessment_payload):
    assessment_payload["reasons"] = [
        {"code": "", "message": "Missing reason code"}
    ]

    with pytest.raises(ValidationError):
        RiskAssessment(**assessment_payload)


def test_rejects_unknown_field(assessment_payload):
    assessment_payload["fake_confidence"] = 100

    with pytest.raises(ValidationError):
        RiskAssessment(**assessment_payload)


def test_rejects_timezone_naive_evaluation(assessment_payload):
    assessment_payload["evaluated_at"] = "2026-12-18T04:45:00"

    with pytest.raises(ValidationError):
        RiskAssessment(**assessment_payload)


def test_assessment_json_round_trip(assessment_payload):
    original = RiskAssessment(**assessment_payload)

    restored = RiskAssessment.model_validate_json(
        original.model_dump_json()
    )

    assert original == restored


def test_accepts_transfer_bounds_without_point_estimate():
    result = TransferEstimate(
        min_seconds=540,
        max_seconds=840,
        basis="FALLBACK",
    )

    assert result.estimate_seconds is None
    assert result.min_seconds == 540
    assert result.max_seconds == 840
