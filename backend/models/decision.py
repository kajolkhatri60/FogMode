from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal


@dataclass(frozen=True)
class TimeRange:
    low_minutes: float
    high_minutes: float

    def __post_init__(self) -> None:
        if self.low_minutes < 0 or self.high_minutes < self.low_minutes:
            raise ValueError("time range must be nonnegative and ordered")


@dataclass(frozen=True)
class ConnectionInput:
    expected_arrival: datetime | None
    expected_departure: datetime | None
    transfer: TimeRange
    arrival_uncertainty_minutes: float | None = None
    departure_uncertainty_minutes: float | None = None
    source_updated_at: datetime | None = None
    now: datetime | None = None
    evidence: Literal["LIVE", "CACHED", "REPLAY", "TIMETABLE"] = "LIVE"


@dataclass
class RiskAssessment:
    status: Literal["UNKNOWN", "SAFE", "AT_RISK", "INFEASIBLE"]
    buffer_low_minutes: float | None
    buffer_high_minutes: float | None
    risk_probability: float | None
    evidence_quality: Literal["INSUFFICIENT", "LOW", "MODERATE", "HIGH"]
    reasons: list[str] = field(default_factory=list)
    available_minutes: float | None = None

