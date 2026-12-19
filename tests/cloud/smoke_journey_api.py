"""Standalone cloud smoke checks for the deployed FogMode Journey API."""

from __future__ import annotations

import argparse
import json
import os
import secrets
import sys
from copy import deepcopy
from pathlib import Path
from uuid import uuid4

import httpx

from backend.models.dashboard import JourneyResponse
from backend.models.journey import JourneyLegInput

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_FIXTURE = REPO_ROOT / "data" / "scenarios" / "journey_normal.json"


def _build_payload(fixture_path: Path, data_mode: str) -> dict[str, object]:
    fixture = JourneyResponse.model_validate_json(
        fixture_path.read_text(encoding="utf-8")
    )
    return {
        "legs": [
            leg.model_dump(mode="json", include=set(JourneyLegInput.model_fields))
            for leg in fixture.legs
        ],
        "connection_station": fixture.connection_station,
        "passenger_profile": fixture.passenger_profile.model_dump(mode="json"),
        "data_mode": data_mode,
    }


def _assert_status(response: httpx.Response, expected: int, label: str) -> None:
    if response.status_code != expected:
        raise AssertionError(
            f"{label}: expected HTTP {expected}, got {response.status_code}: {response.text}"
        )


def run_smoke(
    base_url: str,
    fixture_path: Path,
    allowed_origin: str,
    timeout: float = 30.0,
) -> None:
    base = base_url.rstrip("/")
    replay_payload = _build_payload(fixture_path, "REPLAY")
    live_payload = _build_payload(fixture_path, "LIVE")

    owner_token = secrets.token_urlsafe(32)
    other_token = secrets.token_urlsafe(32)
    owner_headers = {
        "Authorization": f"Bearer {owner_token}",
        "Idempotency-Key": str(uuid4()),
    }
    other_headers = {"Authorization": f"Bearer {other_token}"}

    created_journey_id: str | None = None
    journey_url: str | None = None

    with httpx.Client(timeout=timeout) as client:
        # CORS preflight: allowed vs disallowed origin.
        preflight_ok = client.options(
            f"{base}/journeys",
            headers={
                "Origin": allowed_origin,
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "Authorization,Content-Type,Idempotency-Key",
            },
        )
        _assert_status(preflight_ok, 204, "CORS allowed preflight")
        allow_origin = preflight_ok.headers.get("access-control-allow-origin")
        if allow_origin != allowed_origin:
            raise AssertionError(
                f"CORS allowed origin mismatch: {allow_origin!r} != {allowed_origin!r}"
            )

        preflight_blocked = client.options(
            f"{base}/journeys",
            headers={
                "Origin": "https://evil.example",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "Authorization,Content-Type,Idempotency-Key",
            },
        )
        _assert_status(preflight_blocked, 204, "CORS disallowed preflight")
        if preflight_blocked.headers.get("access-control-allow-origin") is not None:
            raise AssertionError("CORS disallowed origin unexpectedly returned allow-origin")

        # Negative LIVE check (must fail closed with 503 and fresh key).
        live_resp = client.post(
            f"{base}/journeys",
            json=live_payload,
            headers={
                "Authorization": f"Bearer {secrets.token_urlsafe(32)}",
                "Idempotency-Key": str(uuid4()),
            },
        )
        _assert_status(live_resp, 503, "LIVE mode negative check")
        if "no-store" not in live_resp.headers.get("cache-control", "").lower():
            raise AssertionError("503 response missing no-store Cache-Control")

        # 1. Create journey.
        r = client.post(f"{base}/journeys", json=replay_payload, headers=owner_headers)
        _assert_status(r, 201, "1. Create journey")
        original = JourneyResponse.model_validate(r.json())
        created_journey_id = original.journey_id
        journey_url = f"{base}/journeys/{created_journey_id}"

        # 2-3. Retrieve journey & compare to original.
        r = client.get(journey_url, headers={"Authorization": f"Bearer {owner_token}"})
        _assert_status(r, 200, "2. Get journey")
        if JourneyResponse.model_validate(r.json()) != original:
            raise AssertionError("3. Persisted GET response differs from original")

        # 4-5. Duplicate request accepted & returns same journey.
        r = client.post(f"{base}/journeys", json=replay_payload, headers=owner_headers)
        _assert_status(r, 201, "4. Duplicate create")
        if JourneyResponse.model_validate(r.json()) != original:
            raise AssertionError("5. Duplicate create returned different journey")

        # 6. Changed-body idempotency conflict (409).
        changed = deepcopy(replay_payload)
        changed["data_mode"] = "LIVE"
        r = client.post(f"{base}/journeys", json=changed, headers=owner_headers)
        _assert_status(r, 409, "6. Idempotency conflict")

        # 7. Cross-passenger access blocked (404).
        r = client.get(journey_url, headers=other_headers)
        _assert_status(r, 404, "7. Cross-owner isolation")

        # 8. Unauthenticated access blocked (401).
        r = client.get(journey_url)
        _assert_status(r, 401, "8. Missing auth")

        # 9-11. Cancel journey (200), persisted, version incremented.
        r = client.patch(
            journey_url,
            json={"status": "CANCELLED", "expected_version": original.version},
            headers={"Authorization": f"Bearer {owner_token}"},
        )
        _assert_status(r, 200, "9. Cancel journey")
        cancelled = JourneyResponse.model_validate(r.json())
        if cancelled.status.value != "CANCELLED":
            raise AssertionError("10. Cancellation not persisted")
        if cancelled.version != original.version + 1:
            raise AssertionError("11. Version did not increment")

        # 12-13. Cancelled journey retrievable and preserved.
        r = client.get(journey_url, headers={"Authorization": f"Bearer {owner_token}"})
        _assert_status(r, 200, "12. Get cancelled journey")
        if JourneyResponse.model_validate(r.json()) != cancelled:
            raise AssertionError("13. Cancelled state not preserved")

        # 14. Stale version update rejected (409).
        r = client.patch(
            journey_url,
            json={"status": "COMPLETED", "expected_version": original.version},
            headers={"Authorization": f"Bearer {owner_token}"},
        )
        _assert_status(r, 409, "14. Stale version conflict")

        # 15. Original creation response preserved after cancellation.
        r = client.post(f"{base}/journeys", json=replay_payload, headers=owner_headers)
        _assert_status(r, 201, "15. Post-cancel idempotent replay")
        if JourneyResponse.model_validate(r.json()) != original:
            raise AssertionError("15. Original response not preserved after cancellation")

    print(
        json.dumps(
            {
                "status": "PASS",
                "checks_passed": "15/15 + CORS + LIVE_503",
                "journey_id": created_journey_id,
            }
        )
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Smoke-test deployed FogMode Journey API.")
    parser.add_argument(
        "--base-url",
        default=os.environ.get("FOGMODE_API_BASE_URL", ""),
        help="Deployed API base URL (or set FOGMODE_API_BASE_URL).",
    )
    parser.add_argument(
        "--fixture",
        type=Path,
        default=DEFAULT_FIXTURE,
        help="Path to journey_normal.json fixture.",
    )
    parser.add_argument(
        "--allowed-origin",
        default="http://localhost:5173",
        help="Expected CORS allowed origin.",
    )
    args = parser.parse_args()
    if not args.base_url:
        print("Error: provide --base-url or set FOGMODE_API_BASE_URL.", file=sys.stderr)
        return 2
    run_smoke(args.base_url, args.fixture, args.allowed_origin)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
