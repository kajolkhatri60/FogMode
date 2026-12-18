"""Journey API shapes used by planning and assessment integration."""
from datetime import date, datetime
from enum import Enum
from pydantic import Field, field_validator

from backend.models.assessment import ApiModel, Assessment
from backend.models.passenger import PassengerProfile
from backend.models.railway import TrainSnapshot


class JourneyStatus(str, Enum):
    ACTIVE = "ACTIVE"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"


class DataMode(str, Enum):
    LIVE = "LIVE"
    CACHED = "CACHED"
    REPLAY = "REPLAY"


class EvidenceMode(str, Enum):
    TIMETABLE = "TIMETABLE"


class JourneyLeg(ApiModel):
    train_number: str = Field(min_length=1)
    origin_start_date: date
    from_station: str = Field(min_length=1)
    to_station: str = Field(min_length=1)
    coach: str | None = None
    from_stop_sequence: int | None = Field(default=None, ge=0)
    to_stop_sequence: int | None = Field(default=None, ge=0)
    scheduled_departure: datetime | None = None
    scheduled_arrival: datetime | None = None
    interchange_snapshot: TrainSnapshot | None = None

    @field_validator("scheduled_departure", "scheduled_arrival")
    @classmethod
    def dated_times_must_be_aware(cls, value):
        if value is not None and (value.tzinfo is None or value.utcoffset() is None):
            raise ValueError("timestamps must include a timezone")
        return value


class JourneySearchCandidate(ApiModel):
    legs: list[JourneyLeg] = Field(min_length=1)
    connection_station: str | None = None
    assessment: Assessment
    destination_arrival: datetime
    ticket_availability: str = "UNKNOWN"


class JourneySearchResponse(ApiModel):
    items: list[JourneySearchCandidate]
    data_mode: DataMode
    next_cursor: str | None = None


class JourneyAlertSummary(ApiModel):
    alert_id: str
    assessment_id: str
    type: str
    risk_level: str
    message: str
    created_at: datetime
    publish_status: str

    @field_validator("created_at")
    @classmethod
    def alert_time_must_be_aware(cls, value):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("timestamps must include a timezone")
        return value


class Journey(ApiModel):
    journey_id: str
    version: int = Field(ge=1)
    status: JourneyStatus
    data_mode: DataMode
    connection_station: str
    legs: list[JourneyLeg] = Field(min_length=2, max_length=2)
    passenger_profile: PassengerProfile
    created_at: datetime
    updated_at: datetime
    assessment: Assessment
    next_evaluation_at: datetime | None
    latest_alert: JourneyAlertSummary | None

    @field_validator("created_at", "updated_at", "next_evaluation_at")
    @classmethod
    def journey_times_must_be_aware(cls, value):
        if value is not None and (value.tzinfo is None or value.utcoffset() is None):
            raise ValueError("timestamps must include a timezone")
        return value
