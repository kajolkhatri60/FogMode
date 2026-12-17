from __future__ import annotations

from datetime import timezone

from backend.models.decision import ConnectionInput, RiskAssessment


def assess_connection(item: ConnectionInput) -> RiskAssessment:
    """Conservative interval assessment. Probability is intentionally not fabricated."""
    if item.expected_arrival is None or item.expected_departure is None:
        return RiskAssessment("UNKNOWN", None, None, None, "INSUFFICIENT", ["A dated arrival or departure estimate is missing."])
    arrival, departure = item.expected_arrival, item.expected_departure
    if arrival.tzinfo is None or departure.tzinfo is None:
        return RiskAssessment("UNKNOWN", None, None, None, "INSUFFICIENT", ["Connection times must include a timezone."])
    available = (departure.astimezone(timezone.utc) - arrival.astimezone(timezone.utc)).total_seconds() / 60
    if available < 0:
        return RiskAssessment("INFEASIBLE", available - item.transfer.high_minutes, available - item.transfer.low_minutes, None, "MODERATE", ["The connecting departure is before the inbound arrival."], available)
    arrival_u = item.arrival_uncertainty_minutes
    departure_u = item.departure_uncertainty_minutes
    reasons: list[str] = []
    quality = "HIGH"
    uncertainty_missing = arrival_u is None or departure_u is None
    if uncertainty_missing:
        reasons.append("Timing uncertainty is unavailable; the range covers transfer-time variability only.")
        quality = "LOW"
        arrival_u = arrival_u or 0
        departure_u = departure_u or 0
    if arrival_u < 0 or departure_u < 0:
        return RiskAssessment("UNKNOWN", None, None, None, "INSUFFICIENT", ["Timing uncertainty cannot be negative."], available)
    if item.evidence in ("CACHED", "TIMETABLE"):
        quality = "LOW"
        reasons.append(f"Evidence is {item.evidence.lower()} and is not confirmation of current running.")
    if item.source_updated_at and item.now:
        age = (item.now.astimezone(timezone.utc) - item.source_updated_at.astimezone(timezone.utc)).total_seconds() / 60
        if age > 30:
            quality = "LOW"
            reasons.append(f"The source observation is {int(age)} minutes old.")
        elif age > 10 and quality == "HIGH":
            quality = "MODERATE"
            reasons.append("The source observation is aging.")
    low = available - arrival_u - departure_u - item.transfer.high_minutes
    high = available + arrival_u + departure_u - item.transfer.low_minutes
    if low > 0:
        status = "SAFE"
    elif high < 0:
        status = "INFEASIBLE"
    else:
        status = "AT_RISK"
    if uncertainty_missing and status == "SAFE":
        status = "AT_RISK"
        reasons.append("Timing uncertainty is unknown, so the connection cannot be classified safe.")
    if status != "SAFE":
        reasons.append("The plausible connection-buffer range reaches or crosses zero.")
    return RiskAssessment(status, low, high, None, quality, reasons, available)

