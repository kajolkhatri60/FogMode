"""Bounded, lease-protected monitoring of active passenger journeys."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from backend.models.assessment import RiskLevel
from backend.models.dashboard import PublishStatus
from backend.models.journey import DataMode, JourneyStatus
from backend.models.railway import TrainRunIdentity
from backend.railway.reconciliation import reassess_freshness
from backend.repositories.journey import (
    MONITOR_SHARDS,
    DynamoJourneyRepository,
    JourneyLease,
)
from backend.services.decision_bridge import build_risk_assessment
from backend.services.live_resolver import CompositeJourneyResolver
from backend.services.monitor_alerts import PersistentMonitorAlerts
from backend.services.railway_refresh import EvidenceMode, RailwayEvidence

logger = logging.getLogger(__name__)


def guided_replay_assessment(journey):
    """Reuse the personalized replay route for monitoring decisions."""

    from backend.models.assessment import RiskAssessment
    from backend.services.navigation_service import navigation_route

    if journey.data_mode != DataMode.REPLAY or journey.connection_station != "KYN":
        return None

    inbound = journey.legs[0].interchange_snapshot
    outbound = journey.legs[1].interchange_snapshot

    if inbound is None or outbound is None:
        return None

    if inbound.platform not in {"2", "4", "7"} or outbound.platform not in {
        "2",
        "4",
        "7",
    }:
        return None

    if inbound.freshness.value != "FRESH" or outbound.freshness.value != "FRESH":
        return None

    result = navigation_route(
        {
            "station": "KYN",
            "from_platform": inbound.platform,
            "to_platform": outbound.platform,
            "data_mode": "REPLAY",
            "avoid_stairs": (
                "true" if journey.passenger_profile.stairs_excluded else "false"
            ),
        },
        journey=journey,
    )

    if (
        result.get("status") != "SIMULATED"
        or result.get("scenario_preview")
        or result.get("connection_assessment") is None
    ):
        return None

    return RiskAssessment.model_validate(result["connection_assessment"])


@dataclass(frozen=True)
class MonitorRunSummary:
    shards_scanned: int
    claimed: int
    evaluated: int
    completed: int
    expired: int
    skipped_inactive: int
    errors: int


class JourneyMonitorWorker:
    """Reassess due journeys without scanning the complete table."""

    def __init__(
        self,
        *,
        journey_repo: DynamoJourneyRepository,
        resolver: CompositeJourneyResolver,
        alerts: PersistentMonitorAlerts | None = None,
        shard_count: int = MONITOR_SHARDS,
        page_size: int = 25,
        lease_seconds: int = 60,
        interval_seconds: int = 180,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        if not 1 <= shard_count <= MONITOR_SHARDS:
            raise ValueError("Invalid monitoring shard count.")

        if not 1 <= page_size <= 100:
            raise ValueError("Invalid page size.")

        if lease_seconds <= 0 or interval_seconds <= 0:
            raise ValueError("Monitoring durations must be positive.")

        self.journey_repo = journey_repo
        self.resolver = resolver
        self.alerts = alerts
        self.shard_count = shard_count
        self.page_size = page_size
        self.lease_seconds = lease_seconds
        self.interval_seconds = interval_seconds
        self.clock = clock

    def run_once(
        self,
        *,
        max_journeys: int = 2,
    ) -> MonitorRunSummary:
        if not 1 <= max_journeys <= 100:
            raise ValueError("Invalid monitoring batch size.")

        claimed = evaluated = completed = expired = errors = skipped = 0
        shards_scanned = 0

        # Rotate the starting shard to prevent persistent starvation.
        start_shard = (int(self.clock().timestamp()) // 60) % self.shard_count

        for offset in range(self.shard_count):
            if claimed >= max_journeys:
                break

            shard = (start_shard + offset) % self.shard_count

            page = self.journey_repo.query_due_page(
                shard,
                int(self.clock().timestamp()),
                limit=min(
                    self.page_size,
                    max_journeys - claimed,
                ),
            )

            shards_scanned += 1

            for journey_id in page.journey_ids:
                if claimed >= max_journeys:
                    break

                lease = self.journey_repo.claim_due(
                    journey_id,
                    int(self.clock().timestamp()),
                    lease_seconds=self.lease_seconds,
                )

                if lease is None:
                    skipped += 1
                    continue

                claimed += 1

                try:
                    outcome = self._process_lease(lease)
                except Exception as error:  # noqa: BLE001
                    logger.error(
                        "Monitor evaluation failed type=%s",
                        type(error).__name__,
                    )
                    errors += 1
                    continue

                if outcome == "expired":
                    expired += 1
                elif outcome == "completed":
                    evaluated += 1
                    completed += 1
                else:
                    skipped += 1

        return MonitorRunSummary(
            shards_scanned=shards_scanned,
            claimed=claimed,
            evaluated=evaluated,
            completed=completed,
            expired=expired,
            skipped_inactive=skipped,
            errors=errors,
        )

    def _process_lease(self, lease: JourneyLease) -> str:
        journey = lease.journey
        now = self.clock()
        now_epoch = int(now.timestamp())

        if journey.status != JourneyStatus.ACTIVE:
            return "skipped"

        if now_epoch >= lease.monitor_until_epoch:
            committed = self.journey_repo.finish_expired(
                lease,
                now_epoch,
            )
            return "expired" if committed else "skipped"

        evidences = []
        legs = []

        if journey.data_mode == DataMode.REPLAY:
            # Replay uses an explicitly synthetic clock.
            # It must never call the real railway provider.
            assessment_now = journey.assessment.evaluated_at + timedelta(minutes=1)

            effective_mode = DataMode.REPLAY

            for index, leg in enumerate(journey.legs):
                snapshot = leg.interchange_snapshot

                if snapshot is not None:
                    updates = {
                        "source_updated_at": assessment_now,
                        "fetched_at": assessment_now,
                        "source": "MONITOR_REPLAY",
                    }

                    # Demonstrate an incoming fog-delay event once.
                    if (
                        index == 0
                        and journey.version == 1
                        and snapshot.expected_arrival is not None
                    ):
                        updates["expected_arrival"] = (
                            snapshot.expected_arrival + timedelta(minutes=30)
                        )

                    snapshot = reassess_freshness(
                        snapshot.model_copy(update=updates),
                        assessment_now,
                    )

                evidences.append(
                    RailwayEvidence(
                        snapshot=snapshot,
                        mode=(
                            EvidenceMode.LIVE
                            if snapshot is not None
                            else EvidenceMode.UNAVAILABLE
                        ),
                        reason="SYNTHETIC_MONITOR_REPLAY",
                    )
                )

                legs.append(leg.model_copy(update={"interchange_snapshot": snapshot}))

        else:
            assessment_now = now
            refresh = self.resolver.refresh_service

            at_risk = journey.assessment.risk_level in {
                RiskLevel.CAUTION,
                RiskLevel.HIGH_RISK,
                RiskLevel.LIKELY_INFEASIBLE,
                RiskLevel.UNKNOWN,
            }

            interchange_epoch = int(
                (
                    journey.assessment.outbound_departure
                    or journey.legs[1].scheduled_departure
                ).timestamp()
            )

            for index, leg in enumerate(journey.legs):
                if self.resolver.live_enabled and refresh is not None:
                    evidence = refresh.get_evidence(
                        run=TrainRunIdentity(
                            train_number=leg.train_number,
                            origin_start_date=leg.origin_start_date,
                        ),
                        station_code=journey.connection_station,
                        stop_sequence=(
                            leg.to_stop_sequence
                            if index == 0
                            else leg.from_stop_sequence
                        ),
                        interchange_epoch=interchange_epoch,
                        at_risk=at_risk,
                    )
                else:
                    evidence = RailwayEvidence(
                        snapshot=None,
                        mode=EvidenceMode.UNAVAILABLE,
                        reason="LIVE_REFRESH_DISABLED",
                    )

                previous = leg.interchange_snapshot

                if (
                    evidence.snapshot is None
                    and previous is not None
                    and previous.source == "TIMETABLE"
                ):
                    evidence = RailwayEvidence(
                        snapshot=previous,
                        mode=EvidenceMode.CACHED,
                        reason="TIMETABLE_ONLY",
                    )

                evidences.append(evidence)

                snapshot = evidence.snapshot or leg.interchange_snapshot

                if snapshot is not None:
                    snapshot = reassess_freshness(
                        snapshot,
                        self.clock(),
                    )

                legs.append(leg.model_copy(update={"interchange_snapshot": snapshot}))

            effective_mode = (
                DataMode.LIVE
                if all(
                    ev.mode == EvidenceMode.LIVE and ev.snapshot is not None
                    for ev in evidences
                )
                else DataMode.CACHED
            )

            assessment_now = self.clock()

        assessment = build_risk_assessment(
            now=assessment_now,
            data_mode=effective_mode,
            passenger_profile=journey.passenger_profile,
            evidences=(evidences[0], evidences[1]),
        )

        # Use the supported Kalyan route model for replay assessments.
        # Never treat illustrative station geometry as verified live routing.
        if effective_mode == DataMode.REPLAY and journey.connection_station == "KYN":
            candidate = journey.model_copy(
                update={
                    "legs": legs,
                    "assessment": assessment,
                    "data_mode": effective_mode,
                }
            )

            guided = guided_replay_assessment(candidate)

            if guided is not None:
                assessment = guided

        finished_at = self.clock()
        finished_epoch = int(finished_at.timestamp())

        if finished_epoch >= lease.expires_at_epoch:
            return "skipped"

        if finished_epoch >= lease.monitor_until_epoch:
            committed = self.journey_repo.finish_expired(
                lease,
                finished_epoch,
            )
            return "expired" if committed else "skipped"

        interval = (
            min(self.interval_seconds, 60)
            if assessment.risk_level
            in {
                RiskLevel.HIGH_RISK,
                RiskLevel.LIKELY_INFEASIBLE,
                RiskLevel.UNKNOWN,
            }
            else self.interval_seconds
        )

        next_due = min(
            lease.monitor_until_epoch,
            finished_epoch + interval,
        )

        updated = journey.model_copy(
            update={
                "version": journey.version + 1,
                "data_mode": effective_mode,
                "legs": legs,
                "updated_at": finished_at,
                "assessment": assessment,
                "next_evaluation_at": datetime.fromtimestamp(
                    next_due,
                    tz=UTC,
                ),
            }
        )

        if self.alerts is not None:
            updated = self.alerts.stage(
                journey,
                updated,
                finished_at,
            )

        committed = self.journey_repo.complete_monitor(
            lease,
            updated,
            now_epoch=finished_epoch,
            next_due_epoch=next_due,
        )

        if (
            committed
            and self.alerts is not None
            and updated.latest_alert is not None
            and updated.latest_alert.publish_status == PublishStatus.PENDING
        ):
            publish_status = self.alerts.dispatch(
                updated,
                self.clock(),
            )

            if publish_status in (
                PublishStatus.PUBLISHED,
                PublishStatus.FAILED,
            ):
                self.journey_repo.record_alert_publication(
                    updated.journey_id,
                    updated.version,
                    updated.latest_alert.alert_id,
                    publish_status,
                )

        return "completed" if committed else "skipped"


def handle_monitor_event(
    event: dict[str, Any],
    *,
    worker: JourneyMonitorWorker,
) -> dict[str, Any]:
    if event.get("disabled") is True:
        return {"status": "disabled", "summary": None}

    max_journeys = int(event.get("max_journeys", 2))

    summary = worker.run_once(max_journeys=max_journeys)

    return {
        "status": "ok",
        "evaluated_at": worker.clock().isoformat(),
        "summary": asdict(summary),
    }
