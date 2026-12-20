from enum import StrEnum
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from backend.models.assessment import RiskAssessment, RiskLevel
from backend.models.journey import DataMode, JourneyLegInput, JourneyStatus
from backend.models.passenger import PassengerProfile
from backend.models.railway import StationCode, TrainSnapshot, UTCDateTime


class PublishStatus(StrEnum):
    PENDING = "PENDING"
    PUBLISHED = "PUBLISHED"
    FAILED = "FAILED"
    SUPPRESSED = "SUPPRESSED"


class AlertSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    alert_id: str
    assessment_id: str
    type: str
    risk_level: RiskLevel
    message: str
    created_at: UTCDateTime
    publish_status: PublishStatus


class ResolvedJourneyLeg(JourneyLegInput):
    """A journey leg enriched with dated schedule and railway observations."""

    scheduled_departure: UTCDateTime
    scheduled_arrival: UTCDateTime
    interchange_snapshot: TrainSnapshot | None = None

    @model_validator(mode="after")
    def validate_schedule(self) -> Self:
        if self.scheduled_arrival < self.scheduled_departure:
            raise ValueError("Scheduled arrival precedes departure")

        snapshot = self.interchange_snapshot

        if snapshot is not None and (
            snapshot.train_number != self.train_number
            or snapshot.origin_start_date != self.origin_start_date
        ):
            raise ValueError("Snapshot belongs to a different train run")

        return self


class JourneyUpdate(BaseModel):
    version: int
    recorded_at: UTCDateTime
    risk_level: RiskLevel
    changes: list[str]


class JourneyResponse(BaseModel):
    """Complete passenger dashboard response."""

    model_config = ConfigDict(extra="forbid")

    journey_id: str = Field(min_length=1)
    version: int = Field(strict=True, ge=1)
    status: JourneyStatus
    data_mode: DataMode

    connection_station: StationCode
    legs: list[ResolvedJourneyLeg] = Field(
        min_length=2,
        max_length=2,
    )
    passenger_profile: PassengerProfile

    created_at: UTCDateTime
    updated_at: UTCDateTime

    assessment: RiskAssessment
    next_evaluation_at: UTCDateTime | None = None
    latest_alert: AlertSummary | None = None
    update_history: list[JourneyUpdate] = Field(
        default_factory=list,
        max_length=24,
    )

    @model_validator(mode="after")
    def validate_connection(self) -> Self:
        inbound, outbound = self.legs

        if (
            inbound.to_station != self.connection_station
            or outbound.from_station != self.connection_station
        ):
            raise ValueError("Journey connection station mismatch")

        for leg in self.legs:
            if (
                leg.interchange_snapshot is not None
                and leg.interchange_snapshot.station_code != self.connection_station
            ):
                raise ValueError("Snapshot station does not match interchange")

        if self.updated_at < self.created_at:
            raise ValueError("Journey update precedes creation")

        return self
