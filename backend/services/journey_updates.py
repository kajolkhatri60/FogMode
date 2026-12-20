"""Bounded history of meaningful passenger journey updates."""

from backend.models.dashboard import JourneyResponse, JourneyUpdate


def with_update_history(
    previous: JourneyResponse,
    updated: JourneyResponse,
) -> JourneyResponse:
    history = list(previous.update_history)

    if not history:
        history.append(
            JourneyUpdate(
                version=previous.version,
                recorded_at=previous.updated_at,
                risk_level=previous.assessment.risk_level,
                changes=["Previous assessment recorded."],
            )
        )

    old = previous.assessment
    new = updated.assessment
    changes = []

    if old.risk_level != new.risk_level:
        changes.append("Connection outlook changed.")

    if old.inbound_arrival != new.inbound_arrival:
        changes.append("First train arrival estimate changed.")

    if old.outbound_departure != new.outbound_departure:
        changes.append("Connecting train departure estimate changed.")

    if old.transfer != new.transfer:
        changes.append("Transfer estimate changed.")

    if old.evidence_quality != new.evidence_quality:
        changes.append("Reliability of the available information changed.")

    if previous.data_mode != updated.data_mode:
        changes.append("Railway information source changed.")

    for index, (before, after) in enumerate(
        zip(previous.legs, updated.legs, strict=True)
    ):
        label = "First train" if index == 0 else "Connecting train"

        if before.train_number != after.train_number:
            changes.append(f"{label} changed to train {after.train_number}.")

        a = before.interchange_snapshot
        b = after.interchange_snapshot

        if (a.platform if a else None) != (b.platform if b else None):
            changes.append(f"{label} reported platform changed.")

        if (a.freshness if a else None) != (b.freshness if b else None):
            changes.append(f"{label} information freshness changed.")

    if previous.status != updated.status:
        changes.append("Journey monitoring ended.")

    if changes:
        history.append(
            JourneyUpdate(
                version=updated.version,
                recorded_at=updated.updated_at,
                risk_level=new.risk_level,
                changes=changes,
            )
        )

    return updated.model_copy(update={"update_history": history[-24:]})
