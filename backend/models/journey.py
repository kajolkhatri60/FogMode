from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, model_validator

from backend.models.passenger import PassengerProfile
from backend.models.railway import StationCode, TrainRunIdentity


class DataMode(StrEnum):
    LIVE = "LIVE"
    CACHED = "CACHED"
    REPLAY = "REPLAY"


class JourneyStatus(StrEnum):
    ACTIVE = "ACTIVE"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"


class JourneyLegInput(TrainRunIdentity):
    """Passenger-supplied identity of one train leg."""

    from_station: StationCode
    to_station: StationCode

    from_stop_sequence: int | None = Field(
        default=None, strict=True, ge=0
    )

    to_stop_sequence: int | None = Field(
        default=None, strict=True, ge=0
    )

    coach: str | None = Field(
        default=None, min_length=1, max_length=16
    )

    @model_validator(mode="after")
    def validate_leg(self):
        if self.from_station == self.to_station:
            raise ValueError(
                "Origin and destination stations must differ"
            )

        if (
            self.from_stop_sequence is not None
            and self.to_stop_sequence is not None
            and self.from_stop_sequence >= self.to_stop_sequence
        ):
            raise ValueError(
                "Destination must follow origin in the train route"
            )

        return self


class CreateJourneyRequest(BaseModel):
    """Validated request to monitor two connecting trains."""

    model_config = ConfigDict(extra="forbid")

    legs: list[JourneyLegInput] = Field(
        min_length=2,
        max_length=2,
    )

    connection_station: StationCode
    passenger_profile: PassengerProfile
    data_mode: DataMode = DataMode.LIVE

    @model_validator(mode="after")
    def validate_connection(self):
        inbound, outbound = self.legs

        if inbound.to_station != self.connection_station:
            raise ValueError(
                "Incoming train must end at the connection station"
            )

        if outbound.from_station != self.connection_station:
            raise ValueError(
                "Connecting train must start at the connection station"
            )

        if (
            inbound.train_number == outbound.train_number
            and inbound.origin_start_date == outbound.origin_start_date
        ):
            raise ValueError(
                "A connecting journey must contain two distinct train runs"
            )

        if self.data_mode == DataMode.CACHED:
            raise ValueError(
                "CACHED mode is determined by the backend"
            )

        return self
