"""Search contracts using canonical journey and risk models."""

from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from backend.models.assessment import RiskAssessment
from backend.models.dashboard import ResolvedJourneyLeg
from backend.models.railway import StationCode, UTCDateTime


class JourneySearchCandidate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    legs: list[ResolvedJourneyLeg] = Field(
        min_length=2,
        max_length=2,
    )

    connection_station: StationCode
    assessment: RiskAssessment
    destination_arrival: UTCDateTime
    ticket_availability: Literal["UNKNOWN"] = "UNKNOWN"

    @model_validator(mode="after")
    def validate_connection(self) -> Self:
        inbound, outbound = self.legs

        if (
            inbound.to_station != self.connection_station
            or outbound.from_station != self.connection_station
        ):
            raise ValueError("Inconsistent interchange")

        if (
            inbound.train_number,
            inbound.origin_start_date,
        ) == (
            outbound.train_number,
            outbound.origin_start_date,
        ):
            raise ValueError("Connection requires distinct train runs")

        if outbound.scheduled_departure <= inbound.scheduled_arrival:
            raise ValueError("Connection requires positive scheduled transfer time")

        if self.destination_arrival != outbound.scheduled_arrival:
            raise ValueError("Destination arrival mismatch")

        return self


class JourneySearchResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[JourneySearchCandidate]
    data_mode: Literal["CACHED"] = "CACHED"
    next_cursor: str | None = None
