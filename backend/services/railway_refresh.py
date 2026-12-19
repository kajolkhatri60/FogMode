"""Coordinate shared railway evidence retrieval and refresh."""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from backend.models.railway import TrainRunIdentity, TrainSnapshot
from backend.railway.client import (
    RailRadarClient,
    RailwayErrorCode,
    RailwayProviderError,
)
from backend.railway.normalizer import normalize_live_snapshot
from backend.railway.reconciliation import (
    merge_observations,
    reassess_freshness,
)
from backend.railway.refresh_policy import RefreshPolicy
from backend.repositories.quota import DynamoQuotaRepository
from backend.repositories.train_cache import (
    DEFAULT_RETENTION_SECONDS,
    DynamoTrainCacheRepository,
)


class EvidenceMode(StrEnum):
    LIVE = "LIVE"
    CACHED = "CACHED"
    UNAVAILABLE = "UNAVAILABLE"


@dataclass(frozen=True)
class RailwayEvidence:
    snapshot: TrainSnapshot | None
    mode: EvidenceMode
    reason: str
    refresh_after_epoch: int | None = None
    # Complete normalized run for validating scheduled journey endpoints.
    run_snapshots: tuple[TrainSnapshot, ...] = ()


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _find_snapshot(
    snapshots: tuple[TrainSnapshot, ...],
    station_code: str,
    stop_sequence: int | None,
) -> TrainSnapshot | None:
    matches = [
        snapshot
        for snapshot in snapshots
        if snapshot.station_code == station_code
        and (
            stop_sequence is None
            or snapshot.stop_sequence == stop_sequence
        )
    ]

    if len(matches) != 1:
        return None

    return matches[0]


def normalize_train_run(
    payload: dict[str, Any],
    run: TrainRunIdentity,
    fetched_at: datetime,
) -> tuple[TrainSnapshot, ...]:
    """Extract normalized observations for valid passenger halts."""

    route = payload.get("route")

    if not isinstance(route, list) or len(route) > 1000:
        raise RailwayProviderError(
            RailwayErrorCode.INVALID_RESPONSE,
            "Invalid train route.",
        )

    snapshots: list[TrainSnapshot] = []

    for stop in route:
        if not isinstance(stop, dict):
            continue

        if stop.get("isHalt") is not True:
            continue

        station = stop.get("stationCode")
        sequence = stop.get("sequence")

        if not isinstance(station, str):
            continue

        if sequence is not None and type(sequence) is not int:
            continue

        try:
            snapshot = normalize_live_snapshot(
                payload=payload,
                requested_run=run,
                station_code=station,
                fetched_at=fetched_at,
                stop_sequence=sequence,
            )
        except (RailwayProviderError, ValueError):
            continue

        snapshots.append(snapshot)

    if not snapshots:
        raise RailwayProviderError(
            RailwayErrorCode.INVALID_RESPONSE,
            "No usable train observations.",
        )

    return tuple(snapshots)


logger = logging.getLogger(__name__)


class RailwayRefreshService:
    """Quota-guarded live railway evidence service."""

    def __init__(
        self,
        client: RailRadarClient,
        cache: DynamoTrainCacheRepository,
        quota: DynamoQuotaRepository,
        policy: RefreshPolicy | None = None,
        clock: Callable[[], datetime] = _utc_now,
    ) -> None:
        self.client = client
        self.cache = cache
        self.quota = quota
        self.policy = policy or RefreshPolicy()
        self.clock = clock

    def _cached_evidence(
        self,
        run: TrainRunIdentity,
        station_code: str,
        stop_sequence: int | None,
        reason: str,
        *,
        retry_after_epoch: int | None = None,
    ) -> RailwayEvidence:
        now = self.clock()

        cached = self.cache.get(
            run,
            int(now.timestamp()),
        )

        snapshot = (
            _find_snapshot(
                cached.snapshots,
                station_code,
                stop_sequence,
            )
            if cached is not None
            else None
        )

        now_epoch = int(now.timestamp())
        retry_epoch = max(
            retry_after_epoch or 0,
            cached.refresh_after_epoch if cached is not None else 0,
        )
        refresh_after = retry_epoch if retry_epoch > now_epoch else None
        run_snapshots = cached.snapshots if cached is not None else ()

        if snapshot is None:
            return RailwayEvidence(
                snapshot=None,
                mode=EvidenceMode.UNAVAILABLE,
                reason=reason,
                refresh_after_epoch=refresh_after,
                run_snapshots=run_snapshots,
            )

        return RailwayEvidence(
            snapshot=reassess_freshness(snapshot, now),
            mode=EvidenceMode.CACHED,
            reason=reason,
            refresh_after_epoch=refresh_after,
            run_snapshots=run_snapshots,
        )

    def get_evidence(
        self,
        *,
        run: TrainRunIdentity,
        station_code: str,
        stop_sequence: int | None = None,
        interchange_epoch: int | None = None,
        at_risk: bool = False,
    ) -> RailwayEvidence:
        """Return usable live or cached railway evidence."""

        now = self.clock()
        now_epoch = int(now.timestamp())

        cached = self.cache.get(run, now_epoch)

        last_success_epoch = None
        blocked_until = 0

        if cached is not None:
            blocked_until = cached.refresh_after_epoch

            if cached.last_success_at is not None:
                last_success_epoch = int(
                    cached.last_success_at.timestamp()
                )

        decision = self.policy.decide(
            now_epoch=now_epoch,
            interchange_epoch=interchange_epoch,
            last_success_epoch=last_success_epoch,
            blocked_until_epoch=blocked_until,
            at_risk=at_risk,
        )

        if not decision.due:
            return self._cached_evidence(
                run,
                station_code,
                stop_sequence,
                decision.reason.value,
                retry_after_epoch=decision.next_refresh_epoch,
            )

        lease = self.cache.claim(run, now_epoch)

        if lease is None:
            return self._cached_evidence(
                run,
                station_code,
                stop_sequence,
                "REFRESH_IN_PROGRESS_OR_DEFERRED",
                retry_after_epoch=now_epoch + 5,
            )

        reservation_time = self.clock()

        if int(reservation_time.timestamp()) >= lease.expires_at_epoch:
            return self._cached_evidence(
                run,
                station_code,
                stop_sequence,
                "LEASE_EXPIRED",
            )

        if not self.quota.reserve(reservation_time):
            retry_epoch = int(self.clock().timestamp())

            self.cache.fail(
                lease,
                "QUOTA_DEFERRED",
                retry_epoch,
                retry_epoch + 60,
            )

            return self._cached_evidence(
                run,
                station_code,
                stop_sequence,
                "QUOTA_DEFERRED",
            )

        if int(self.clock().timestamp()) >= lease.expires_at_epoch:
            return self._cached_evidence(
                run,
                station_code,
                stop_sequence,
                "LEASE_EXPIRED",
            )

        try:
            payload = self.client.get_live_train(
                run.train_number,
                start_date=run.origin_start_date,
            )

            fetched_at = self.clock()

            incoming = normalize_train_run(
                payload,
                run,
                fetched_at,
            )

            merged = merge_observations(
                lease.previous.snapshots,
                incoming,
            )

        except RailwayProviderError as error:
            failed_at = int(self.clock().timestamp())

            retry_seconds = (
                900
                if error.code == RailwayErrorCode.RATE_LIMITED
                else 120
            )

            logger.warning(
                "railway_refresh_provider_error run_key=%s train_number=%s origin_start_date=%s error_code=%s status_code=%s retry_seconds=%s",
                f"{run.train_number}:{run.origin_start_date.isoformat()}",
                run.train_number,
                run.origin_start_date.isoformat(),
                error.code.value,
                error.status_code,
                retry_seconds,
            )

            if error.code == RailwayErrorCode.RATE_LIMITED:
                self.quota.defer_until(
                    datetime.fromtimestamp(
                        failed_at + retry_seconds,
                        tz=UTC,
                    )
                )

            self.cache.fail(
                lease,
                error.code.value,
                failed_at,
                failed_at + retry_seconds,
            )

            return self._cached_evidence(
                run,
                station_code,
                stop_sequence,
                error.code.value,
            )

        completed_at = int(self.clock().timestamp())

        try:
            committed = self.cache.complete(
                lease,
                merged,
                completed_at,
                completed_at + 60,
                completed_at + DEFAULT_RETENTION_SECONDS,
            )
        except ValueError:
            self.cache.fail(
                lease,
                "INVALID_OBSERVATIONS",
                completed_at,
                completed_at + 120,
            )

            return self._cached_evidence(
                run,
                station_code,
                stop_sequence,
                "INVALID_OBSERVATIONS",
            )

        if not committed:
            return self._cached_evidence(
                run,
                station_code,
                stop_sequence,
                "REFRESH_OWNERSHIP_LOST",
            )

        selected = _find_snapshot(
            merged,
            station_code,
            stop_sequence,
        )

        if selected is None:
            return RailwayEvidence(
                snapshot=None,
                mode=EvidenceMode.UNAVAILABLE,
                reason="STATION_EVIDENCE_MISSING_OR_AMBIGUOUS",
                run_snapshots=merged,
            )

        latest = _find_snapshot(
            incoming,
            station_code,
            stop_sequence,
        )

        mode = (
            EvidenceMode.LIVE
            if selected == latest
            else EvidenceMode.CACHED
        )

        return RailwayEvidence(
            snapshot=reassess_freshness(
                selected,
                self.clock(),
            ),
            mode=mode,
            reason=(
                "REFRESH_SUCCEEDED"
                if mode == EvidenceMode.LIVE
                else "STRONGER_CACHED_EVIDENCE_RETAINED"
            ),
            run_snapshots=merged,
        )
