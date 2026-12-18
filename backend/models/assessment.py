"""API-contract models for the risk assessment returned by the decision engine."""
from __future__ import annotations

from datetime import datetime
from enum import Enum
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class RiskLevel(str, Enum):
    NORMAL = "NORMAL"
    CAUTION = "CAUTION"
    HIGH_RISK = "HIGH_RISK"
    LIKELY_INFEASIBLE = "LIKELY_INFEASIBLE"
    UNKNOWN = "UNKNOWN"


class AssessmentMethod(str, Enum):
    INTERVAL = "INTERVAL"
    EMPIRICAL_MONTE_CARLO = "EMPIRICAL_MONTE_CARLO"
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"


class EvidenceQuality(str, Enum):
    SUFFICIENT = "SUFFICIENT"
    LIMITED = "LIMITED"
    INSUFFICIENT = "INSUFFICIENT"


class TransferBasis(str, Enum):
    GUIDED = "GUIDED"
    UNGUIDED = "UNGUIDED"
    ASSISTED = "ASSISTED"
    FALLBACK = "FALLBACK"
    UNKNOWN = "UNKNOWN"


class RecommendedAction(str, Enum):
    NONE = "NONE"
    PREPARE = "PREPARE"
    NAVIGATE = "NAVIGATE"
    REVIEW_RESCUE = "REVIEW_RESCUE"
    CHECK_PLAN_B = "CHECK_PLAN_B"
    VERIFY_INFORMATION = "VERIFY_INFORMATION"


class ApiModel(BaseModel):
    model_config = ConfigDict(extra="forbid", use_enum_values=True)


class AssessmentReason(ApiModel):
    code: str
    message: str


class TransferAssessment(ApiModel):
    estimate_seconds: int | None = Field(default=None, ge=0)
    min_seconds: int | None = Field(default=None, ge=0)
    max_seconds: int | None = Field(default=None, ge=0)
    basis: TransferBasis = TransferBasis.UNKNOWN
    route_id: str | None = None

    @model_validator(mode="after")
    def ordered_transfer_range(self):
        if self.min_seconds is not None and self.max_seconds is not None and self.min_seconds > self.max_seconds:
            raise ValueError("transfer min_seconds must not exceed max_seconds")
        if self.estimate_seconds is not None and self.min_seconds is not None and self.estimate_seconds < self.min_seconds:
            raise ValueError("transfer estimate must not be below min_seconds")
        if self.estimate_seconds is not None and self.max_seconds is not None and self.estimate_seconds > self.max_seconds:
            raise ValueError("transfer estimate must not exceed max_seconds")
        return self


class BufferRange(ApiModel):
    min: int | None = None
    max: int | None = None

    @model_validator(mode="after")
    def ordered_when_known(self):
        if self.min is not None and self.max is not None and self.min > self.max:
            raise ValueError("buffer range min must not exceed max")
        return self


class Assessment(ApiModel):
    assessment_id: str
    evaluated_at: datetime
    method: AssessmentMethod
    risk_level: RiskLevel
    miss_probability: float | None = Field(default=None, ge=0, le=1)
    evidence_quality: EvidenceQuality
    inbound_arrival: datetime | None = None
    outbound_departure: datetime | None = None
    available_seconds: int | None = None
    transfer: TransferAssessment = Field(default_factory=TransferAssessment)
    buffer_seconds: int | None = None
    buffer_range_seconds: BufferRange = Field(default_factory=BufferRange)
    latest_feasible_arrival: datetime | None = None
    conservative_latest_arrival: datetime | None = None
    reasons: list[AssessmentReason] = Field(default_factory=list)
    recommended_action: RecommendedAction

    @field_validator("evaluated_at", "inbound_arrival", "outbound_departure", "latest_feasible_arrival", "conservative_latest_arrival")
    @classmethod
    def timestamps_must_be_timezone_aware(cls, value):
        if value is not None and (value.tzinfo is None or value.utcoffset() is None):
            raise ValueError("timestamps must include a timezone")
        return value
