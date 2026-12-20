from types import SimpleNamespace

from backend.services.planner import scheduled_margin_rank


def assessment(available, minimum, maximum, risk="CAUTION"):
    return SimpleNamespace(
        available_seconds=available,
        transfer=SimpleNamespace(
            min_seconds=minimum,
            max_seconds=maximum,
        ),
        risk_level=risk,
    )


def test_comfortable_scheduled_connection():
    assert scheduled_margin_rank(assessment(3600, 600, 1200)) == 0


def test_tight_scheduled_connection():
    assert scheduled_margin_rank(assessment(1200, 600, 1080)) == 1


def test_insufficient_transfer_time():
    assert scheduled_margin_rank(assessment(600, 900, 1200)) == 3


def test_unknown_transfer_duration():
    assert scheduled_margin_rank(assessment(3600, None, None)) == 2


def test_high_risk_not_promoted():
    assert scheduled_margin_rank(assessment(3600, 600, 1200, "HIGH_RISK")) == 1


def test_unknown_risk_not_promoted():
    assert scheduled_margin_rank(assessment(3600, 600, 1200, "UNKNOWN")) == 2


def test_personalization_changes_suitability():
    available = 1800

    light_luggage = assessment(available, 480, 900)

    heavy_luggage = assessment(available, 1080, 1920)

    assert scheduled_margin_rank(light_luggage) == 0
    assert scheduled_margin_rank(heavy_luggage) == 1
