"""Normalized train-run station observations shared by adapters and the engine."""
from __future__ import annotations

from datetime import date, datetime
from enum import Enum
from pydantic import Field, field_validator

from backend.models.assessment import ApiModel


class TrainStatus(str, Enum):
    SCHEDULED = "SCHEDULED"
    RUNNING = "RUNNING"
    ARRIVED = "ARRIVED"
    DEPARTED = "DEPARTED"
    CANCELLED = "CANCELLED"
    UNKNOWN = "UNKNOWN"


class TimingProvenance(str, Enum):
    OBSERVED = "OBSERVED"
    PREDICTED = "PREDICTED"
    SCHEDULED = "SCHEDULED"
    UNKNOWN = "UNKNOWN"


class Freshness(str, Enum):
    FRESH = "FRESH"
    STALE = "STALE"
    UNKNOWN = "UNKNOWN"


class TrainSnapshot(ApiModel):
    train_number: str = Field(min_length=1)
    origin_start_date: date
    station_code: str = Field(min_length=1)
    stop_sequence: int | None = Field(default=None, ge=0)
    scheduled_arrival: datetime | None = None
    scheduled_departure: datetime | None = None
    expected_arrival: datetime | None = None
    expected_departure: datetime | None = None
    actual_arrival: datetime | None = None
    actual_departure: datetime | None = None
    platform: str | None = None
    status: TrainStatus = TrainStatus.UNKNOWN
    timing_provenance: TimingProvenance = TimingProvenance.UNKNOWN
    platform_provenance: TimingProvenance = TimingProvenance.UNKNOWN
    source: str = "UNKNOWN"
    source_updated_at: datetime | None = None
    fetched_at: datetime | None = None
    freshness: Freshness = Freshness.UNKNOWN

    @field_validator("scheduled_arrival", "scheduled_departure", "expected_arrival", "expected_departure",
                     "actual_arrival", "actual_departure", "source_updated_at", "fetched_at")
    @classmethod
    def timestamps_must_be_timezone_aware(cls, value):
        if value is not None and (value.tzinfo is None or value.utcoffset() is None):
            raise ValueError("timestamps must include a timezone")
        return value

    @property
    def run_key(self) -> str:
        return f"{self.train_number}#{self.origin_start_date.isoformat()}"
