"""End-to-end smoke test of the deployed FogMode MVP."""

import argparse
import json
import secrets
import time
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import httpx

parser = argparse.ArgumentParser()
parser.add_argument("--base-url", required=True)
args = parser.parse_args()

BASE = args.base_url.rstrip("/")
OWNER = secrets.token_urlsafe(32)
HEADERS = {"Authorization": f"Bearer {OWNER}"}

passed = 0
journey_path = None
share_id = None


def check(label, condition):
    global passed

    assert condition, f"FAIL: {label}"
    passed += 1
    print(f"PASS: {label}", flush=True)


with httpx.Client(timeout=30) as client:

    def call(method, path, expected=200, token=None, **kwargs):
        headers = dict(HEADERS)

        if token:
            headers["Authorization"] = f"Bearer {token}"

        headers.update(kwargs.pop("headers", {}))

        time.sleep(0.3)

        response = client.request(
            method,
            BASE + path,
            headers=headers,
            **kwargs,
        )

        if response.status_code != expected:
            raise AssertionError(
                f"{method} {path}: expected {expected}, received {response.status_code}"
            )

        return response.json() if response.content else None

    try:
        trains = call(
            "GET",
            "/trains/search",
            params={
                "from": "KYN",
                "to": "BBB",
                "date": "2026-12-18",
                "data_mode": "REPLAY",
            },
        )

        check(
            "Train search",
            trains["data_mode"] == "REPLAY" and bool(trains["items"]),
        )

        connections = call(
            "GET",
            "/journeys/search",
            params={
                "from": "AAA",
                "to": "BBB",
                "date": "2026-12-17",
                "data_mode": "REPLAY",
            },
        )

        check(
            "Two-leg connection planning",
            bool(connections["items"]),
        )

        navigation_query = {
            "station": "KYN",
            "from_platform": "2",
            "to_platform": "7",
            "data_mode": "REPLAY",
        }

        standard = call(
            "GET",
            "/navigation/route",
            params=navigation_query,
        )

        accessible = call(
            "GET",
            "/navigation/route",
            params={
                **navigation_query,
                "avoid_stairs": "true",
            },
        )

        check(
            "Accessibility-aware navigation",
            "BRIDGE" in standard["path"]
            and "LIFT_A" in accessible["path"]
            and accessible["physically_verified"] is False,
        )

        catalog = call("GET", "/replay/scenarios")

        check(
            "Dynamic replay scenario catalog",
            bool(catalog["scenarios"]),
        )

        payload = json.loads(Path("data/scenarios/journey_request.json").read_text())

        journey = call(
            "POST",
            "/journeys",
            expected=201,
            json=payload,
            headers={"Idempotency-Key": str(uuid4())},
        )

        journey_path = f"/journeys/{journey['journey_id']}"

        check(
            "Persistent journey creation",
            journey["status"] == "ACTIVE",
        )

        original_train = journey["legs"][1]["train_number"]

        rescue = call("GET", journey_path + "/rescue")

        check(
            "Plan B recommendations",
            rescue["ticket_availability_verified"] is False,
        )

        alternative = next(
            item
            for item in rescue["options"]
            if item["kind"] == "ALTERNATE_TRAIN" and item["feasible"]
        )

        switched = call(
            "POST",
            journey_path + "/switch",
            json={
                "option_id": alternative["option_id"],
                "expected_version": rescue["journey_version"],
            },
        )

        check(
            "Journey switching",
            switched["legs"][1]["train_number"] != original_train
            and switched["legs"][1]["train_number"] == alternative["train_number"]
            and switched["journey_id"] == journey["journey_id"],
        )

        current = call("GET", journey_path)

        check(
            "Switched train persisted",
            current["legs"][1]["train_number"] == switched["legs"][1]["train_number"],
        )

        call(
            "POST",
            journey_path + "/switch",
            expected=409,
            json={
                "option_id": alternative["option_id"],
                "expected_version": rescue["journey_version"],
            },
        )

        check("Stale switch rejected", True)

        booking = call(
            "POST",
            journey_path + "/porter-bookings",
            expected=201,
            json={
                "option_id": "rescue_assistance",
                "expected_version": current["version"],
            },
        )

        booking_path = journey_path + "/porter-bookings/" + booking["booking_id"]

        check(
            "Simulated porter assistance",
            booking["status"] == "CONFIRMED" and booking["simulation"] is True,
        )

        retrieved = call("GET", booking_path)

        check(
            "OTP not exposed in retrieval",
            "demo_otp" not in retrieved and "otp_hash" not in retrieved,
        )

        call(
            "POST",
            booking_path + "/verify",
            expected=403,
            json={"otp": booking["demo_otp"]},
        )

        call(
            "PATCH",
            booking_path,
            expected=403,
            json={"status": "COMPLETED"},
        )

        operator_token = booking["operator_token"]

        call(
            "PATCH",
            booking_path,
            token=operator_token,
            json={"status": "AT_PICKUP"},
        )

        verified = call(
            "POST",
            booking_path + "/verify",
            token=operator_token,
            json={"otp": booking["demo_otp"]},
        )

        check(
            "Porter pickup verification",
            verified["status"] == "IN_PROGRESS",
        )

        completed = call(
            "PATCH",
            booking_path,
            token=operator_token,
            json={"status": "COMPLETED"},
        )

        check(
            "Porter assistance completion",
            completed["status"] == "COMPLETED",
        )

        share = call(
            "POST",
            journey_path + "/share",
            expected=201,
            json={"expires_in_seconds": 3600},
        )

        share_id = share["share_id"]

        shared = call(
            "GET",
            "/shared/journey",
            token=share["share_token"],
        )

        check(
            "Private family sharing",
            shared["read_only"] is True
            and "passenger_profile" not in shared
            and all("coach" not in leg for leg in shared["legs"]),
        )

        call(
            "GET",
            journey_path,
            expected=404,
            token=share["share_token"],
        )

        check("Share token cannot access owner dashboard", True)

        call(
            "DELETE",
            journey_path + "/share/" + share_id,
            expected=204,
        )

        call(
            "GET",
            "/shared/journey",
            expected=404,
            token=share["share_token"],
        )

        check("Share revocation", True)

        share_id = None

        feedback_payload = {
            "type": "TRANSFER_TIME",
            "station_code": current["connection_station"],
            "duration_seconds": 690,
            "observed_at": datetime.now(UTC).isoformat(),
        }

        feedback_headers = {
            "Idempotency-Key": str(uuid4()),
        }

        report = call(
            "POST",
            journey_path + "/feedback",
            expected=202,
            json=feedback_payload,
            headers=feedback_headers,
        )

        check(
            "Passenger feedback persisted",
            report["status"] == "PENDING_REVIEW"
            and report["used_for_calibration"] is False,
        )

        repeated = call(
            "POST",
            journey_path + "/feedback",
            expected=202,
            json=feedback_payload,
            headers=feedback_headers,
        )

        check("Feedback idempotency", repeated == report)

        print("\nWaiting for monitoring of replacement train...", flush=True)

        deadline = time.monotonic() + 240

        while time.monotonic() < deadline:
            monitored = call("GET", journey_path)

            print(
                f"Version={monitored['version']} | "
                f"Outbound={monitored['legs'][1]['train_number']} | "
                f"Risk={monitored['assessment']['risk_level']}",
                flush=True,
            )

            if monitored["version"] > switched["version"]:
                break

            time.sleep(10)
        else:
            raise AssertionError("Monitoring did not advance.")

        check(
            "EventBridge monitors replacement train",
            monitored["legs"][1]["train_number"] == switched["legs"][1]["train_number"],
        )

        print(f"\n{passed}/19 PRODUCT CHECKS PASSED")
        print("FOGMODE CLOUD MVP VERIFIED")

    finally:
        if journey_path:
            if share_id:
                try:
                    call(
                        "DELETE",
                        journey_path + "/share/" + share_id,
                        expected=204,
                    )
                except (httpx.HTTPError, AssertionError, ValueError):
                    print("Share cleanup needs manual review")

            for _ in range(3):
                latest = call("GET", journey_path)

                if latest["status"] != "ACTIVE":
                    break

                result = client.patch(
                    BASE + journey_path,
                    headers=HEADERS,
                    json={
                        "status": "CANCELLED",
                        "expected_version": latest["version"],
                    },
                )

                if result.status_code == 200:
                    print("PASS: Test journey monitoring cancelled")
                    break

                if result.status_code != 409:
                    print("Journey cleanup needs manual review")
                    break

                time.sleep(1)
