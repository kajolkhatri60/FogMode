"""API-contract models for bounded connection-rescue options."""
from datetime import datetime
from enum import Enum
from pydantic import Field

from backend.models.assessment import ApiModel
from backend.models.journey import JourneyLeg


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


class RescueOptionResult(ApiModel):
    option_id: str
    kind: RescueKind
    feasibility: Feasibility
    transfer_seconds: int | None = None
    buffer_seconds: int | None = None
    action_deadline: datetime | None = None
    reason: str
    alternative_leg: JourneyLeg | None = None
    availability: Availability


class RescueResponse(ApiModel):
    journey_version: int = Field(ge=1)
    assessment_id: str
    options: list[RescueOptionResult]
    recommended_option_id: str | None = None
