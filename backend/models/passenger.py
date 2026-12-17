from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class Mobility(StrEnum):
    STANDARD = "STANDARD"
    SLOW_WALKING = "SLOW_WALKING"
    WHEELCHAIR = "WHEELCHAIR"


class Luggage(StrEnum):
    NONE = "NONE"
    LIGHT = "LIGHT"
    HEAVY = "HEAVY"


class StationFamiliarity(StrEnum):
    FAMILIAR = "FAMILIAR"
    FIRST_VISIT = "FIRST_VISIT"
    UNKNOWN = "UNKNOWN"


class PassengerProfile(BaseModel):
    """Passenger characteristics relevant to transfer estimation."""

    model_config = ConfigDict(extra="forbid")

    mobility: Mobility
    luggage: Luggage
    station_familiarity: StationFamiliarity
    party_size: int = Field(strict=True, gt=0)
    avoid_stairs: bool = Field(strict=True)

    @property
    def stairs_excluded(self) -> bool:
        return self.avoid_stairs or self.mobility == Mobility.WHEELCHAIR
