from datetime import UTC, date, datetime
from enum import StrEnum
from typing import Annotated

from pydantic import AfterValidator, AwareDatetime, BaseModel, ConfigDict, Field


class TrainStatus(StrEnum):
    SCHEDULED = "SCHEDULED"
    RUNNING = "RUNNING"
    ARRIVED = "ARRIVED"
    DEPARTED = "DEPARTED"
    CANCELLED = "CANCELLED"
    UNKNOWN = "UNKNOWN"


class DataProvenance(StrEnum):
    OBSERVED = "OBSERVED"
    PREDICTED = "PREDICTED"
    SCHEDULED = "SCHEDULED"
    UNKNOWN = "UNKNOWN"


class Freshness(StrEnum):
    FRESH = "FRESH"
    STALE = "STALE"
    UNKNOWN = "UNKNOWN"


def normalize_utc(value: datetime) -> datetime:
    return value.astimezone(UTC)


UTCDateTime = Annotated[
    AwareDatetime,
    AfterValidator(normalize_utc),
]

TrainNumber = Annotated[
    str,
    Field(strict=True, pattern=r"^[0-9]{1,10}$"),
]

StationCode = Annotated[
    str,
    Field(strict=True, pattern=r"^[A-Z0-9]{1,10}$"),
]


class TrainRunIdentity(BaseModel):
    """Identifies a particular dated train run."""

    model_config = ConfigDict(extra="forbid")

    train_number: TrainNumber
    origin_start_date: date


class TrainSnapshot(TrainRunIdentity):
    """Normalized railway observations at a specific station."""

    station_code: StationCode
    stop_sequence: int | None = Field(default=None, ge=0)

    scheduled_arrival: UTCDateTime | None = None
    scheduled_departure: UTCDateTime | None = None

    expected_arrival: UTCDateTime | None = None
    expected_departure: UTCDateTime | None = None

    actual_arrival: UTCDateTime | None = None
    actual_departure: UTCDateTime | None = None

    platform: str | None = None

    status: TrainStatus = TrainStatus.UNKNOWN

    timing_provenance: DataProvenance = DataProvenance.UNKNOWN
    platform_provenance: DataProvenance = DataProvenance.UNKNOWN

    source: str = Field(min_length=1)

    source_updated_at: UTCDateTime | None = None
    fetched_at: UTCDateTime | None = None

    freshness: Freshness = Freshness.UNKNOWN
