"""API-contract models for bounded connection-rescue options."""

from enum import Enum

from pydantic import BaseModel, ConfigDict, Field

from backend.models.dashboard import ResolvedJourneyLeg
from backend.models.railway import UTCDateTime


class RescueKind(str, Enum):
    NAVIGATION = "NAVIGATION"
    PORTER = "PORTER"
    ALTERNATIVE_SERVICE = "ALTERNATIVE_SERVICE"


class Feasibility(str, Enum):
    FEASIBLE = "FEASIBLE"
    UNCERTAIN = "UNCERTAIN"
    INFEASIBLE = "INFEASIBLE"
    UNAVAILABLE = "UNAVAILABLE"


class Availability(str, Enum):
    NOT_REQUIRED = "NOT_REQUIRED"
    CONFIRMED = "CONFIRMED"
    UNKNOWN = "UNKNOWN"
    UNAVAILABLE = "UNAVAILABLE"


class RescueOptionResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    option_id: str
    kind: RescueKind
    feasibility: Feasibility
    transfer_seconds: int | None = None
    buffer_seconds: int | None = None
    action_deadline: UTCDateTime | None = None
    reason: str
    alternative_leg: ResolvedJourneyLeg | None = None
    availability: Availability


class RescueResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    journey_version: int = Field(ge=1)
    assessment_id: str
    options: list[RescueOptionResult]
    recommended_option_id: str | None = None
