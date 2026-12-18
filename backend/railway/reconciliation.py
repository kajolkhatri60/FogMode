"""Conservative reconciliation of normalized train observations."""

from datetime import datetime

from backend.models.railway import Freshness, TrainSnapshot
from backend.repositories.train_cache import stop_key

PROVENANCE_STRENGTH = {
    "UNKNOWN": 0,
    "SCHEDULED": 1,
    "PREDICTED": 2,
    "OBSERVED": 3,
}


def choose_observation(
    previous: TrainSnapshot,
    incoming: TrainSnapshot,
) -> TrainSnapshot:
    """Protect newer and stronger evidence from weaker updates."""

    if (
        previous.train_number != incoming.train_number
        or previous.origin_start_date != incoming.origin_start_date
        or stop_key(previous) != stop_key(incoming)
    ):
        raise ValueError("Cannot reconcile different train stops.")

    old_time = previous.source_updated_at
    new_time = incoming.source_updated_at

    if old_time is not None and (
        new_time is None or new_time < old_time
    ):
        return previous

    if incoming.fetched_at < previous.fetched_at:
        return previous

    old_strength = PROVENANCE_STRENGTH[
        previous.timing_provenance.value
    ]

    new_strength = PROVENANCE_STRENGTH[
        incoming.timing_provenance.value
    ]

    if new_strength < old_strength:
        return previous

    if (
        previous.actual_arrival is not None
        and incoming.actual_arrival is None
    ):
        return previous

    if (
        previous.actual_departure is not None
        and incoming.actual_departure is None
    ):
        return previous

    if (
        old_time == new_time
        and incoming.fetched_at == previous.fetched_at
        and new_strength == old_strength
    ):
        return previous

    return incoming


def merge_observations(
    previous: tuple[TrainSnapshot, ...],
    incoming: tuple[TrainSnapshot, ...],
) -> tuple[TrainSnapshot, ...]:
    """Merge stop observations without deleting missing stops."""

    merged = {
        stop_key(snapshot): snapshot
        for snapshot in previous
    }

    for snapshot in incoming:
        key = stop_key(snapshot)

        if key in merged:
            merged[key] = choose_observation(
                merged[key],
                snapshot,
            )
        else:
            merged[key] = snapshot

    return tuple(merged.values())


def reassess_freshness(
    snapshot: TrainSnapshot,
    now: datetime,
    max_age_seconds: int = 300,
) -> TrainSnapshot:
    """Recalculate freshness without changing source timestamps."""

    if now.utcoffset() is None:
        raise ValueError("Assessment time must be timezone-aware.")

    if max_age_seconds <= 0:
        raise ValueError("Maximum evidence age must be positive.")

    source_time = snapshot.source_updated_at

    if source_time is None:
        freshness = Freshness.UNKNOWN
    else:
        age = (now - source_time).total_seconds()

        if age < 0:
            freshness = Freshness.UNKNOWN
        elif age > max_age_seconds:
            freshness = Freshness.STALE
        else:
            freshness = Freshness.FRESH

    return snapshot.model_copy(
        update={"freshness": freshness}
    )
