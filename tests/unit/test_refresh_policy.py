import pytest

from backend.railway.refresh_policy import (
    RefreshPolicy,
    RefreshReason,
)

NOW = 1_800_000_000


@pytest.fixture
def policy():
    return RefreshPolicy()


@pytest.mark.parametrize(
    ("seconds_remaining", "at_risk", "expected"),
    [
        (20_000, False, 1800),
        (20_000, True, 1800),
        (10801, False, 1800),
        (10800, False, 900),
        (3601, False, 900),
        (3600, False, 300),
        (1201, True, 300),
        (1200, True, 120),
        (1200, False, 300),
        (600, True, 120),
        (600, False, 300),
        (0, True, 120),
        (-60, True, 120),
        (None, False, 300),
        (None, True, 300),
    ],
)
def test_adaptive_intervals(
    policy,
    seconds_remaining,
    at_risk,
    expected,
):
    assert policy.select_interval(
        seconds_remaining,
        at_risk,
    ) == expected


def test_cache_miss_requires_refresh(policy):
    decision = policy.decide(
        now_epoch=NOW,
        interchange_epoch=NOW + 3600,
        last_success_epoch=None,
        blocked_until_epoch=0,
        at_risk=False,
    )

    assert decision.due is True
    assert decision.reason == RefreshReason.CACHE_MISS
    assert decision.next_refresh_epoch == NOW


def test_recent_observation_can_be_reused(policy):
    decision = policy.decide(
        now_epoch=NOW,
        interchange_epoch=NOW + 7200,
        last_success_epoch=NOW - 60,
        blocked_until_epoch=0,
        at_risk=False,
    )

    assert decision.due is False
    assert decision.interval_seconds == 900
    assert decision.reason == RefreshReason.CADENCE_WAIT
    assert decision.next_refresh_epoch == NOW + 840


def test_refresh_at_exact_boundary(policy):
    decision = policy.decide(
        now_epoch=NOW,
        interchange_epoch=NOW + 600,
        last_success_epoch=NOW - 120,
        blocked_until_epoch=0,
        at_risk=True,
    )

    assert decision.due is True
    assert decision.reason == RefreshReason.INTERVAL_ELAPSED


def test_refresh_interval_not_yet_elapsed(policy):
    decision = policy.decide(
        now_epoch=NOW,
        interchange_epoch=NOW + 600,
        last_success_epoch=NOW - 119,
        blocked_until_epoch=0,
        at_risk=True,
    )

    assert decision.due is False
    assert decision.next_refresh_epoch == NOW + 1


def test_risk_escalation_accelerates_refresh(policy):
    common = {
        "now_epoch": NOW,
        "interchange_epoch": NOW + 600,
        "last_success_epoch": NOW - 180,
        "blocked_until_epoch": 0,
    }

    safe = policy.decide(**common, at_risk=False)
    risky = policy.decide(**common, at_risk=True)

    assert safe.due is False
    assert risky.due is True

    assert safe.interval_seconds == 300
    assert risky.interval_seconds == 120


def test_provider_cooldown_overrides_critical_connection(policy):
    decision = policy.decide(
        now_epoch=NOW,
        interchange_epoch=NOW + 300,
        last_success_epoch=NOW - 600,
        blocked_until_epoch=NOW + 60,
        at_risk=True,
    )

    assert decision.due is False
    assert decision.reason == RefreshReason.SHARED_COOLDOWN
    assert decision.next_refresh_epoch == NOW + 60


def test_cache_miss_cannot_bypass_cooldown(policy):
    decision = policy.decide(
        now_epoch=NOW,
        interchange_epoch=NOW + 300,
        last_success_epoch=None,
        blocked_until_epoch=NOW + 120,
        at_risk=True,
    )

    assert decision.due is False
    assert decision.reason == RefreshReason.SHARED_COOLDOWN


def test_longer_cadence_takes_precedence(policy):
    decision = policy.decide(
        now_epoch=NOW,
        interchange_epoch=NOW + 20_000,
        last_success_epoch=NOW - 100,
        blocked_until_epoch=NOW + 30,
        at_risk=False,
    )

    assert decision.due is False
    assert decision.reason == RefreshReason.CADENCE_WAIT
    assert decision.next_refresh_epoch == NOW + 1700


def test_cooldown_expiry_allows_refresh(policy):
    decision = policy.decide(
        now_epoch=NOW,
        interchange_epoch=NOW + 300,
        last_success_epoch=NOW - 600,
        blocked_until_epoch=NOW,
        at_risk=True,
    )

    assert decision.due is True


def test_unknown_interchange_time(policy):
    decision = policy.decide(
        now_epoch=NOW,
        interchange_epoch=None,
        last_success_epoch=NOW - 300,
        blocked_until_epoch=0,
        at_risk=False,
    )

    assert decision.due is True
    assert decision.interval_seconds == 300


@pytest.mark.parametrize(
    "changes",
    [
        {"critical_interval": 0},
        {"near_interval": 60},
        {"approaching_interval": 100},
        {"distant_interval": 600},
        {"critical_window": 0},
        {"near_window": 600},
        {"approaching_window": 1200},
    ],
)
def test_invalid_policy_configuration(changes):
    with pytest.raises(ValueError):
        RefreshPolicy(**changes)


def test_custom_policy_configuration():
    policy = RefreshPolicy(
        critical_interval=180,
        near_interval=600,
        approaching_interval=1200,
        distant_interval=2400,
    )

    assert policy.select_interval(600, True) == 180
    assert policy.select_interval(20_000, False) == 2400
