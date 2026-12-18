from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class TimeRange:
    low_minutes: float
    high_minutes: float

    def __post_init__(self) -> None:
        if (
            not math.isfinite(self.low_minutes)
            or not math.isfinite(self.high_minutes)
            or self.low_minutes < 0
            or self.high_minutes < self.low_minutes
        ):
            raise ValueError("time range must be nonnegative and ordered")
