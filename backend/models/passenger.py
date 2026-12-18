"""Passenger transfer preferences; intentionally contains no medical data."""
from enum import Enum
from pydantic import Field

from backend.models.assessment import ApiModel


class Mobility(str, Enum):
    STANDARD = "STANDARD"
    SLOW_WALKING = "SLOW_WALKING"
    WHEELCHAIR = "WHEELCHAIR"


class Luggage(str, Enum):
    NONE = "NONE"
    LIGHT = "LIGHT"
    HEAVY = "HEAVY"


class StationFamiliarity(str, Enum):
    FAMILIAR = "FAMILIAR"
    FIRST_VISIT = "FIRST_VISIT"
    UNKNOWN = "UNKNOWN"


class PassengerProfile(ApiModel):
    mobility: Mobility = Mobility.STANDARD
    luggage: Luggage = Luggage.NONE
    station_familiarity: StationFamiliarity = StationFamiliarity.UNKNOWN
    party_size: int = Field(default=1, ge=1)
    avoid_stairs: bool = False
