from enum import StrEnum
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from backend.models.railway import UTCDateTime


class RiskLevel(StrEnum):
    NORMAL = "NORMAL"
    CAUTION = "CAUTION"
    HIGH_RISK = "HIGH_RISK"
    LIKELY_INFEASIBLE = "LIKELY_INFEASIBLE"
    UNKNOWN = "UNKNOWN"


class AssessmentMethod(StrEnum):
    INTERVAL = "INTERVAL"
    EMPIRICAL_MONTE_CARLO = "EMPIRICAL_MONTE_CARLO"
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"


class EvidenceQuality(StrEnum):
    SUFFICIENT = "SUFFICIENT"
    LIMITED = "LIMITED"
    INSUFFICIENT = "INSUFFICIENT"


class TransferBasis(StrEnum):
    GUIDED = "GUIDED"
    UNGUIDED = "UNGUIDED"
    ASSISTED = "ASSISTED"
    FALLBACK = "FALLBACK"
    UNKNOWN = "UNKNOWN"


class RecommendedAction(StrEnum):
    NONE = "NONE"
    PREPARE = "PREPARE"
    NAVIGATE = "NAVIGATE"
    REVIEW_RESCUE = "REVIEW_RESCUE"
    CHECK_PLAN_B = "CHECK_PLAN_B"
    VERIFY_INFORMATION = "VERIFY_INFORMATION"


Seconds = Annotated[int, Field(strict=True)]

NonNegativeSeconds = Annotated[
    int, Field(strict=True, ge=0)
]

Probability = Annotated[
    float, Field(strict=True, ge=0, le=1, allow_inf_nan=False)
]


class BufferRange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    min: Seconds
    max: Seconds

    @model_validator(mode="after")
    def validate_range(self) -> Self:
        if self.min > self.max:
            raise ValueError("Minimum buffer cannot exceed maximum buffer")

        return self


class TransferEstimate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    estimate_seconds: NonNegativeSeconds | None = None
    min_seconds: NonNegativeSeconds | None = None
    max_seconds: NonNegativeSeconds | None = None
    basis: TransferBasis = TransferBasis.UNKNOWN
    route_id: str | None = None

    @model_validator(mode="after")
    def validate_transfer_range(self) -> Self:
        if (self.min_seconds is None) != (self.max_seconds is None):
            raise ValueError("Both transfer bounds must be provided together")

        if self.min_seconds is not None and self.max_seconds is not None:
            if self.min_seconds > self.max_seconds:
                raise ValueError("Invalid transfer duration range")

            if self.estimate_seconds is not None:
                if not (
                    self.min_seconds
                    <= self.estimate_seconds
                    <= self.max_seconds
                ):
                    raise ValueError("Estimate must lie within transfer range")

        return self


class RiskReason(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1)
    message: str = Field(min_length=1)


class RiskAssessment(BaseModel):
    """Explainable assessment of a passenger's connecting journey."""

    model_config = ConfigDict(extra="forbid")

    assessment_id: str = Field(min_length=1)
    evaluated_at: UTCDateTime

    method: AssessmentMethod
    risk_level: RiskLevel
    miss_probability: Probability | None = None
    evidence_quality: EvidenceQuality

    inbound_arrival: UTCDateTime | None = None
    outbound_departure: UTCDateTime | None = None

    available_seconds: Seconds | None = None
    transfer: TransferEstimate

    buffer_seconds: Seconds | None = None
    buffer_range_seconds: BufferRange | None = None

    latest_feasible_arrival: UTCDateTime | None = None
    conservative_latest_arrival: UTCDateTime | None = None

    reasons: list[RiskReason] = Field(default_factory=list)
    recommended_action: RecommendedAction

    @model_validator(mode="after")
    def validate_assessment(self) -> Self:
        if self.miss_probability is not None:
            if self.method != AssessmentMethod.EMPIRICAL_MONTE_CARLO:
                raise ValueError(
                    "Numerical probability requires an empirical assessment"
                )

            if self.risk_level == RiskLevel.UNKNOWN:
                raise ValueError(
                    "Unknown risk cannot provide a numerical probability"
                )

        if self.method == AssessmentMethod.INSUFFICIENT_DATA:
            if self.risk_level != RiskLevel.UNKNOWN:
                raise ValueError("Insufficient data requires unknown risk")

        if (
            self.available_seconds is not None
            and self.transfer.estimate_seconds is not None
            and self.buffer_seconds is not None
        ):
            expected_buffer = (
                self.available_seconds - self.transfer.estimate_seconds
            )

            if self.buffer_seconds != expected_buffer:
                raise ValueError("Connection buffer is inconsistent")

        return self
