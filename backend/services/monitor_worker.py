"""Bounded, shard-aware EventBridge monitoring worker for active journeys."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from backend.models.journey import DataMode, JourneyStatus
from backend.repositories.journey import DynamoJourneyRepository, JourneyLease
from backend.services.decision_bridge import build_risk_assessment
from backend.services.live_resolver import CompositeJourneyResolver
from backend.services.railway_refresh import EvidenceMode, RailwayEvidence


@dataclass(frozen=True)
class MonitorRunSummary:
    """Summary of one bounded EventBridge tick."""

    shards_scanned: int
    claimed: int
    evaluated: int
    completed: int
    expired: int
    skipped_inactive: int
    errors: int


class JourneyMonitorWorker:
    """Poll due journeys across shards, claim leases, re-evaluate, and release."""

    def __init__(
        self,
        *,
        journey_repo: DynamoJourneyRepository,
        resolver: CompositeJourneyResolver,
        shard_count: int = 8,
        page_size: int = 25,
        lease_seconds: int = 60,
        interval_seconds: int = 180,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        if shard_count <= 0:
            raise ValueError("shard_count must be positive")
        if page_size <= 0:
            raise ValueError("page_size must be positive")
        if lease_seconds <= 0:
            raise ValueError("lease_seconds must be positive")
        if interval_seconds <= 0:
            raise ValueError("interval_seconds must be positive")

        self.journey_repo = journey_repo
        self.resolver = resolver
        self.shard_count = shard_count
        self.page_size = page_size
        self.lease_seconds = lease_seconds
        self.interval_seconds = interval_seconds
        self.clock = clock

    def run_once(self, *, max_journeys: int = 100) -> MonitorRunSummary:
        now = self.clock().astimezone(UTC)
        now_epoch = int(now.timestamp())
        lease_until_epoch = now_epoch + self.lease_seconds

        claimed = 0
        evaluated = 0
        completed = 0
        expired = 0
        skipped_inactive = 0
        errors = 0

        for shard_idx in range(self.shard_count):
            if claimed >= max_journeys:
                break
            shard = f"ACTIVE#{shard_idx:02d}"
            page = self.journey_repo.list_due_journeys(
                shard,
                now_epoch=now_epoch,
                limit=min(self.page_size, max_journeys - claimed),
            )
            for candidate in page.items:
                if claimed >= max_journeys:
                    break
                lease = self.journey_repo.claim_monitor(
                    candidate.journey_id,
                    now_epoch=now_epoch,
                    lease_until_epoch=lease_until_epoch,
                )
                if lease is None:
                    continue
                claimed += 1
                outcome = self._process_lease(lease, now=now, now_epoch=now_epoch)
                if outcome == "expired":
                    expired += 1
                elif outcome == "skipped":
                    skipped_inactive += 1
                elif outcome == "error":
                    errors += 1
                else:
                    evaluated += 1
                    completed += 1

        return MonitorRunSummary(
            shards_scanned=self.shard_count,
            claimed=claimed,
            evaluated=evaluated,
            completed=completed,
            expired=expired,
            skipped_inactive=skipped_inactive,
            errors=errors,
        )

    def _process_lease(
        self,
        lease: JourneyLease,
        *,
        now: datetime,
        now_epoch: int,
    ) -> str:
        journey = lease.journey
        if journey.status != JourneyStatus.ACTIVE:
            return "skipped"

        if now_epoch >= lease.monitor_until_epoch:
            self.journey_repo.expire_monitor(lease, now_epoch=now_epoch)
            return "expired"

        try:
            refresh = self.resolver.refresh_service
            evidences: tuple[RailwayEvidence, RailwayEvidence] | None = None
            effective_mode = DataMode.REPLAY

            if self.resolver.live_enabled and refresh is not None:
                leg_in, leg_out = journey.legs
                ev_in = refresh.get_evidence(
                    leg_in.train_number,
                    leg_in.origin_start_date,
                    journey.connection_station,
                    leg_in.stop_sequence,
                    now=now,
                )
                ev_out = refresh.get_evidence(
                    leg_out.train_number,
                    leg_out.origin_start_date,
                    journey.connection_station,
                    leg_out.stop_sequence,
                    now=now,
                )
                evidences = (ev_in, ev_out)
                if any(ev.mode == EvidenceMode.CACHED for ev in evidences):
                    effective_mode = DataMode.CACHED
                elif all(ev.mode == EvidenceMode.LIVE for ev in evidences):
                    effective_mode = DataMode.LIVE
                else:
                    effective_mode = DataMode.REPLAY

            if evidences is not None and all(ev.snapshot is not None for ev in evidences):
                assessment = build_risk_assessment(
                    now=now,
                    data_mode=effective_mode,
                    passenger_profile=journey.passenger_profile,
                    evidences=evidences,
                )
            else:
                assessment = journey.assessment.model_copy(
                    update={"evaluated_at": now}
                )

            next_due = min(
                lease.monitor_until_epoch,
                now_epoch + self.interval_seconds,
            )
            updated = journey.model_copy(
                update={
                    "version": journey.version + 1,
                    "data_mode": effective_mode,
                    "updated_at": now,
                    "assessment": assessment,
                    "next_evaluation_at": datetime.fromtimestamp(next_due, tz=UTC),
                }
            )
            self.journey_repo.complete_monitor(
                lease,
                updated,
                next_due_epoch=next_due,
                now_epoch=now_epoch,
            )
            return "completed"
        except Exception:  # noqa: BLE001
            return "error"


def handle_monitor_event(
    event: dict[str, Any],
    *,
    worker: JourneyMonitorWorker,
) -> dict[str, Any]:
    """Lambda/EventBridge adapter for scheduled monitoring ticks."""
    if event.get("disabled") is True:
        return {"status": "disabled", "summary": None}
    max_journeys = int(event.get("max_journeys", 100))
    summary = worker.run_once(max_journeys=max_journeys)
    return {
        "status": "ok",
        "evaluated_at": datetime.now(UTC).isoformat(),
        "summary": {
            "shards_scanned": summary.shards_scanned,
            "claimed": summary.claimed,
            "evaluated": summary.evaluated,
            "completed": summary.completed,
            "expired": summary.expired,
            "skipped_inactive": summary.skipped_inactive,
            "errors": summary.errors,
        },
    }
