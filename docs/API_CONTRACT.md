# FogMode — API Contract

**Version 1 · Proposed implementation contract**

This document is the agreement between the React client, AWS API handlers and the shared Python decision engine. The client renders the assessment returned by the backend; it does not independently calculate risk or decide when to alert.

- [Architecture](ARCHITECTURE.md) — infrastructure and system responsibilities
- [Algorithms](ALGORITHMS.md) — decision logic and worked examples

## 1. Follow the passenger

A passenger adds two trains, receives a connection-risk assessment, checks rescue options and follows a route or switches to another service.

| Passenger action | API | Backend result |
|---|---|---|
| Find a train | `GET /trains/search` | Dated services |
| Find a safer two-leg itinerary | `GET /journeys/search` | Ranked connection candidates |
| Track both trains | `POST /journeys` | Saved journey and initial assessment |
| Open the dashboard | `GET /journeys/{id}` | Latest status, both legs, risk, next action |
| Review rescue options | `GET /journeys/{id}/rescue` | Feasible interventions and alternative services |
| Accept an alternative | `POST /journeys/{id}/switch` | Updated monitored itinerary |
| Stop monitoring | `PATCH /journeys/{id}` | Completed or cancelled journey |

The dashboard uses a single journey response rather than fetching both trains, risk and alerts separately. Scheduled monitoring is independent of the browser.

## 2. Common rules

| Item | Convention |
|---|---|
| Base URL | Deployment-provided HTTPS URL + `/v1`; local mock uses the same paths |
| Format | JSON, `Content-Type: application/json` for request bodies |
| Time | ISO 8601 UTC timestamps; display in IST. `origin_start_date` is the train's starting date in IST |
| Identity | Train numbers and station codes are strings; preserve leading zeros |
| Units | Durations in seconds, distances in metres, risk probability 0–1 |
| Missing data | JSON `null`, never silently convert an unknown value to zero |
| Version | Monotonically increasing integer `version` on each journey write |
| Client polling | Start at 30 seconds while visible; pause offline/hidden; backend controls provider refresh independently |
| Authentication | Planned MVP guest bearer token: client generates a cryptographically random 256-bit token; backend stores only its hash as owner identity. HTTPS required; never log token |
| Mutation retries | `Idempotency-Key` header for journey creation, switch, booking and sharing. Same owner + endpoint + key + body returns the original result; changed body returns 409 |

All journey-specific resources require ownership verification. The share endpoint uses a separate scoped read-only token. Guest identity does not provide account recovery; losing the token means losing control of that journey.

Successful responses return the resource directly (or `{"items":[]}` for lists). Errors use the common body in section 10.

## 3. Shared data models

### 3.1 Train identity and normalized station snapshot

A train number alone is not enough: an overnight train may start one day and reach Kalyan the next.

```json
{
  "train_number": "12919",
  "origin_start_date": "2026-12-17",
  "station_code": "KYN",
  "stop_sequence": 8,
  "scheduled_arrival": "2026-12-18T04:30:00Z",
  "scheduled_departure": "2026-12-18T04:35:00Z",
  "expected_arrival": "2026-12-18T05:03:00Z",
  "expected_departure": "2026-12-18T05:08:00Z",
  "actual_arrival": null,
  "actual_departure": null,
  "platform": "2",
  "status": "RUNNING",
  "timing_provenance": "PREDICTED",
  "platform_provenance": "PREDICTED",
  "source": "SCENARIO_FIXTURE",
  "source_updated_at": "2026-12-18T04:44:00Z",
  "fetched_at": "2026-12-18T04:45:00Z",
  "freshness": "FRESH"
}
```

All examples are synthetic replay fixtures, not actual train schedules or platform allocations.

| Field | Allowed values / rules |
|---|---|
| Train run key | `train_number + origin_start_date`; station snapshot adds `station_code + stop_sequence` |
| `status` | `SCHEDULED`, `RUNNING`, `ARRIVED`, `DEPARTED`, `CANCELLED`, `UNKNOWN` |
| Provenance | `OBSERVED`, `PREDICTED`, `SCHEDULED`, `UNKNOWN` |
| `freshness` | `FRESH`, `STALE`, `UNKNOWN`, evaluated at assessment time |
| Timestamps, platform, stop sequence | Nullable when absent. If a station repeats in a train route, require its stop sequence |
| `source` | Adapter identifier, e.g. `RAILRADAR`, `TIMETABLE`, `SCENARIO_FIXTURE` |

Do not infer actual train arrival from an ETA. Reject older source updates rather than overwriting newer observations. Cached data retains original source timestamps.

### 3.2 Passenger profile

```json
{
  "mobility": "STANDARD",
  "luggage": "HEAVY",
  "station_familiarity": "FIRST_VISIT",
  "party_size": 1,
  "avoid_stairs": false
}
```

- Mobility: `STANDARD`, `SLOW_WALKING`, `WHEELCHAIR`.
- Luggage: `NONE`, `LIGHT`, `HEAVY`.
- Familiarity: `FAMILIAR`, `FIRST_VISIT`, `UNKNOWN`.
- Party size: positive integer. Wheelchair implies stairs are excluded, irrespective of `avoid_stairs`.
- No passenger medical information is needed.

## 4. Search and create a journey

### Search

| Method & path | Required query parameters | Optional |
|---|---|---|
| `GET /trains/search` | `from`, `to`, `date` (boarding date IST) | `limit` (1–50, default 20), `cursor` |
| `GET /journeys/search` | `from`, `to`, `date` | `limit` (1–20, default 10), `avoid_stairs`, `mobility`, `luggage`, `station_familiarity`, `party_size` |

Direct search returns `items` of dated leg objects, `data_mode`, `next_cursor` (nullable). Each leg has `train_number`, `origin_start_date`, `from_station`, `to_station`, `scheduled_departure`, `scheduled_arrival`, nullable `from_stop_sequence`, `to_stop_sequence`, and `coach` (null unless supplied by passenger).

Journey search returns `items` containing `legs` (two leg objects), `connection_station`, `assessment` (same structure as section 5), `destination_arrival`, and `ticket_availability` (`UNKNOWN` unless independently verified). No booking is implied. Timetable-only search must not assert live risk certainty.

### Create — `POST /journeys`

Request:

```json
{
  "legs": [
    {
      "train_number": "12919",
      "origin_start_date": "2026-12-17",
      "from_station": "AAA",
      "to_station": "KYN",
      "coach": "B2"
    },
    {
      "train_number": "12101",
      "origin_start_date": "2026-12-18",
      "from_station": "KYN",
      "to_station": "BBB",
      "coach": "B3"
    }
  ],
  "connection_station": "KYN",
  "passenger_profile": {
    "mobility": "STANDARD",
    "luggage": "HEAVY",
    "station_familiarity": "FIRST_VISIT",
    "party_size": 1,
    "avoid_stairs": false
  },
  "data_mode": "REPLAY"
}
```

`AAA` and `BBB` are placeholder stations used only in fixtures. Coach is optional and nullable. The backend resolves scheduled timestamps and validates the dated services, their order and station match. Reject incompatible legs with 422. A provider outage with no usable timetable returns 503, not an invented itinerary.

**201 Created:** full journey resource (section 5); monitoring state `ACTIVE`. If the timetable is known but live evidence is missing, create the journey with an `UNKNOWN` assessment. Clients may request LIVE or REPLAY; CACHED is selected by the backend when live evidence is unavailable. REPLAY is allowed only in a configured demo environment.

## 5. Dashboard — `GET /journeys/{id}`

The most important contract in FogMode. All fields below are required in the response; nullable values are explicit. To keep each leg self-contained, include its input fields, resolved scheduled times, nullable stop sequences and `interchange_snapshot` (section 3.1, nullable if not available).

```json
{
  "journey_id": "j_demo_001",
  "version": 4,
  "status": "ACTIVE",
  "data_mode": "REPLAY",
  "connection_station": "KYN",
  "legs": [
    {
      "train_number": "12919",
      "origin_start_date": "2026-12-17",
      "from_station": "AAA",
      "to_station": "KYN",
      "coach": "B2",
      "from_stop_sequence": 0,
      "to_stop_sequence": 8,
      "scheduled_departure": "2026-12-17T16:30:00Z",
      "scheduled_arrival": "2026-12-18T04:30:00Z",
      "interchange_snapshot": {
        "train_number": "12919",
        "origin_start_date": "2026-12-17",
        "station_code": "KYN",
        "stop_sequence": 8,
        "scheduled_arrival": "2026-12-18T04:30:00Z",
        "scheduled_departure": "2026-12-18T04:35:00Z",
        "expected_arrival": "2026-12-18T05:03:00Z",
        "expected_departure": "2026-12-18T05:08:00Z",
        "actual_arrival": null,
        "actual_departure": null,
        "platform": "2",
        "status": "RUNNING",
        "timing_provenance": "PREDICTED",
        "platform_provenance": "PREDICTED",
        "source": "SCENARIO_FIXTURE",
        "source_updated_at": "2026-12-18T04:44:00Z",
        "fetched_at": "2026-12-18T04:45:00Z",
        "freshness": "FRESH"
      }
    },
    {
      "train_number": "12101",
      "origin_start_date": "2026-12-18",
      "from_station": "KYN",
      "to_station": "BBB",
      "coach": "B3",
      "from_stop_sequence": 2,
      "to_stop_sequence": 10,
      "scheduled_departure": "2026-12-18T05:15:00Z",
      "scheduled_arrival": "2026-12-18T08:00:00Z",
      "interchange_snapshot": {
        "train_number": "12101",
        "origin_start_date": "2026-12-18",
        "station_code": "KYN",
        "stop_sequence": 2,
        "scheduled_arrival": "2026-12-18T05:10:00Z",
        "scheduled_departure": "2026-12-18T05:15:00Z",
        "expected_arrival": "2026-12-18T05:10:00Z",
        "expected_departure": "2026-12-18T05:15:00Z",
        "actual_arrival": null,
        "actual_departure": null,
        "platform": "7",
        "status": "RUNNING",
        "timing_provenance": "PREDICTED",
        "platform_provenance": "PREDICTED",
        "source": "SCENARIO_FIXTURE",
        "source_updated_at": "2026-12-18T04:44:00Z",
        "fetched_at": "2026-12-18T04:45:00Z",
        "freshness": "FRESH"
      }
    }
  ],
  "passenger_profile": {
    "mobility": "STANDARD",
    "luggage": "HEAVY",
    "station_familiarity": "FIRST_VISIT",
    "party_size": 1,
    "avoid_stairs": false
  },
  "created_at": "2026-12-18T04:00:00Z",
  "updated_at": "2026-12-18T04:45:00Z",
  "assessment": {
    "assessment_id": "a_demo_004",
    "evaluated_at": "2026-12-18T04:45:00Z",
    "method": "INTERVAL",
    "risk_level": "HIGH_RISK",
    "miss_probability": null,
    "evidence_quality": "LIMITED",
    "inbound_arrival": "2026-12-18T05:03:00Z",
    "outbound_departure": "2026-12-18T05:15:00Z",
    "available_seconds": 720,
    "transfer": {
      "estimate_seconds": 660,
      "min_seconds": 540,
      "max_seconds": 840,
      "basis": "GUIDED",
      "route_id": "route_demo_01"
    },
    "buffer_seconds": 60,
    "buffer_range_seconds": {
      "min": -540,
      "max": 360
    },
    "latest_feasible_arrival": "2026-12-18T05:04:00Z",
    "conservative_latest_arrival": "2026-12-18T05:01:00Z",
    "reasons": [
      {
        "code": "INBOUND_DELAY",
        "message": "First train is expected 33 minutes late."
      },
      {
        "code": "SHORT_TRANSFER_BUFFER",
        "message": "Only one minute of estimated spare time."
      },
      {
        "code": "TIMING_UNCERTAIN",
        "message": "Plausible later arrivals can make the transfer infeasible."
      }
    ],
    "recommended_action": "REVIEW_RESCUE"
  },
  "next_evaluation_at": "2026-12-18T04:47:00Z",
  "latest_alert": null
}
```

The sample uses a plausible inbound arrival range 05:00–05:10 UTC, fixed outbound departure and guided transfer range 9–14 minutes. It is not a calibrated prediction.

| Assessment field | Values and interpretation |
|---|---|
| `risk_level` | `NORMAL`, `CAUTION`, `HIGH_RISK`, `LIKELY_INFEASIBLE`, `UNKNOWN` |
| `method` | `INTERVAL`, `EMPIRICAL_MONTE_CARLO`, `INSUFFICIENT_DATA` |
| `miss_probability` | Nullable number 0–1; only populate from a validated model, never from an arbitrary score |
| `evidence_quality` | `SUFFICIENT`, `LIMITED`, `INSUFFICIENT` |
| `transfer.basis` | `GUIDED`, `UNGUIDED`, `ASSISTED`, `FALLBACK`, `UNKNOWN` |
| `recommended_action` | `NONE`, `PREPARE`, `NAVIGATE`, `REVIEW_RESCUE`, `CHECK_PLAN_B`, `VERIFY_INFORMATION` |

Time fields in the assessment, transfer durations, range, buffer, route ID and latest arrival/deadline are nullable where evidence is insufficient. `reasons` is always an array of machine-readable codes and human-readable messages. Other stable codes: `OUTBOUND_DELAY`, `PLATFORM_CHANGED`, `PLATFORM_UNKNOWN`, `STALE_DATA`, `TRANSFER_UNKNOWN`, `SERVICE_CANCELLED`, `NO_FEASIBLE_TRANSFER`.

An observed outbound departure or cancellation invalidates that original connection regardless of the point buffer.

Journey lifecycle: `ACTIVE` → `COMPLETED` or `CANCELLED`. Risk is not lifecycle state. `PATCH /journeys/{id}` accepts `{"status":"COMPLETED","expected_version":4}` or `CANCELLED`, returns updated resource, and stops future monitoring.

### Live, cache and replay

| Mode | UI behaviour |
|---|---|
| `LIVE` | Backend uses live provider data when available. Individual fields can still be predicted or stale. |
| `CACHED` | Backend supplies last-known or timetable data; show original timestamps and freshness. |
| `REPLAY` | Clearly labelled synthetic/historical demonstration; no real passenger notifications or actual bookings. |

The offline PWA stores the last successful response locally, marks it **offline / last known**, and does not pretend a fresh evaluation occurred. The underlying journey can still be monitored by AWS while the phone is offline.

## 6. Rescue and Plan B

### `GET /journeys/{id}/rescue`

```json
{
  "journey_version": 4,
  "assessment_id": "a_demo_004",
  "options": [
    {
      "option_id": "opt_guided",
      "kind": "NAVIGATION",
      "feasibility": "UNCERTAIN",
      "transfer_seconds": 660,
      "buffer_seconds": 60,
      "action_deadline": null,
      "reason": "Guided route may help, but timing is uncertain.",
      "alternative_leg": null,
      "availability": "NOT_REQUIRED"
    },
    {
      "option_id": "opt_porter",
      "kind": "PORTER",
      "feasibility": "UNAVAILABLE",
      "transfer_seconds": null,
      "buffer_seconds": null,
      "action_deadline": null,
      "reason": "No confirmed assistance provider.",
      "alternative_leg": null,
      "availability": "UNKNOWN"
    }
  ],
  "recommended_option_id": null
}
```

- Kind: `NAVIGATION`, `PORTER`, `ALTERNATIVE_SERVICE`.
- Feasibility: `FEASIBLE`, `UNCERTAIN`, `INFEASIBLE`, `UNAVAILABLE`.
- Availability: `NOT_REQUIRED`, `CONFIRMED`, `UNKNOWN`, `UNAVAILABLE`.
- Alternative services include a dated leg object, destination arrival and ticket availability. Recommendations may be null. Never recommend unconfirmed assistance as feasible.
- Option IDs are scoped to the journey version; recalculate on a platform or material timing change.

### `POST /journeys/{id}/switch`

Request: `{"option_id":"opt_alternative_01","expected_version":4}`.

Only an alternative-service option can replace a leg. Revalidate its date, departure and feasibility before committing. On success return the updated journey (version 5 or higher). Return 409 for outdated options/versions. This changes monitoring, not railway reservations.

## 7. Navigation and learning

| Endpoint | Request / response |
|---|---|
| `GET /stations/{code}/graph` | Returns station graph: `station_code`, `graph_version`, `verification_status`, `nodes`, `edges`, `attribution` |
| `POST /journeys/{id}/route` | Body: `start_node_id`, `expected_version`. Route from passenger-confirmed landmark to current target; profile from journey |
| `POST /journeys/{id}/feedback` | Submit a timed transfer or station condition report |

Graph nodes: `node_id`, latitude, longitude, level, landmark label, nullable platform. Edges: `edge_id`, `from_node_id`, `to_node_id`, `distance_m`, `kind` (WALK, STAIRS, LIFT, RAMP), `verified`, `accessible` (boolean or null), `condition` (OPEN, CLOSED, UNKNOWN). Directed edges only; bidirectional paths require both directions. Graph verification: VERIFIED, PARTIAL, UNVERIFIED. Only verified permitted edges may produce a real navigation route.

Route response: `route_id`, `graph_version`, `journey_version`, `status` (FOUND, NO_ROUTE, UNKNOWN), nullable `distance_m`, `walking_seconds` and `geometry` (GeoJSON LineString, longitude before latitude), `steps` (ordered objects with `instruction`, `landmark_node_id`, `distance_m`), `destination_precision` (PLATFORM, COACH, UNKNOWN), `reason` (nullable). For NO_ROUTE or UNKNOWN, return null geometry and empty steps. No fabricated indoor positioning; coach-level instructions require validated offsets.

Navigation is a candidate action; a preview request must not silently change the active assessment. Route recalculation due to changed platform uses the latest journey version.

Feedback example:

```json
{
  "type": "TRANSFER_TIME",
  "route_id": "route_demo_01",
  "duration_seconds": 690,
  "observed_at": "2026-12-18T05:14:00Z"
}
```

For `STATION_CONDITION`, supply `edge_id`, `condition` (CROWDED, CLOSED, LIFT_UNAVAILABLE), and `observed_at`. Reject references outside the journey's station. Return 202 with `report_id` and `status: PENDING_REVIEW`. Single unverified reports do not automatically become routing truth or training data.

## 8. Assistance, sharing and alerts

These are extension contracts. The risk engine and Plan B must work without them.

| Method & endpoint | Body / response |
|---|---|
| POST `/journeys/{id}/porter-bookings` | Body: `option_id`, `expected_version`. 201 booking with `booking_id`, `status`, `mode`, nullable `pickup_landmark`, `expires_at`. 409 if unavailable/expired. |
| GET `/journeys/{id}/porter-bookings/{booking_id}` | Current booking, owner only |
| POST `/journeys/{id}/porter-bookings/{booking_id}/verify` | Body: `otp` (string); success returns updated booking |
| PATCH `/journeys/{id}/porter-bookings/{booking_id}` | Body: `status: CANCELLED` |
| POST `/journeys/{id}/share` | Body: `expires_in_seconds` (60–86400); returns `share_id`, one-time-returned `share_token`, `expires_at` |
| DELETE `/journeys/{id}/share/{share_id}` | 204, revoke access |
| GET `/shared/journey` | Separate share bearer token; return only journey legs, current risk, freshness and alert summary (no passenger profile, contact, OTP or write access) |
| GET `/journeys/{id}/alerts` | Returns `items`, optional `next_cursor`; latest first |

Booking states: REQUESTED → CONFIRMED → IN_PROGRESS → COMPLETED, or CANCELLED / EXPIRED / UNAVAILABLE. For prototype use `mode: REPLAY`, never represent simulated porters as real confirmations. A real provider integration and completion flow are future work. OTP: short-lived, single-use, stored hashed, attempt-limited, never in API read responses or logs. Real delivery requires a separate configured channel; do not expose OTP via a share link.

The share token is random, hashed at rest and revoked/expired by application checks. A client can carry it in a URL fragment, then send it as a bearer token to the share endpoint (not a query parameter).

Alert fields: `alert_id`, `assessment_id`, `type`, `risk_level`, `message`, `created_at`, `publish_status` (PENDING, PUBLISHED, FAILED, SUPPRESSED). PUBLISHED means handed to the notification service, not proof of delivery. Initially use a configured, confirmed notification channel for live demo alerts; passenger-managed subscription setup is outside the first implementation contract.

## 9. Backend event contract (not public HTTP)

EventBridge triggers monitoring of due journeys. Scheduled Lambda invokes the same decision core as the API; provider snapshots are shared per train run and refreshed within quota.

```json
{
  "event_type": "JOURNEY_EVALUATION_REQUESTED",
  "event_id": "evt_demo_001",
  "journey_id": "j_demo_001",
  "expected_version": 4,
  "trigger": "SCHEDULED_TICK",
  "occurred_at": "2026-12-18T04:47:00Z"
}
```

Other triggers: JOURNEY_CREATED, PLATFORM_CHANGED, TRAIN_UPDATE, ACTION_DEADLINE, JOURNEY_SWITCHED. This is the internal normalized message shape; EventBridge scheduler's native event is adapted by the monitor. It does not require creating an EventBridge rule for each passenger.

Write new assessment with a conditional version check. If another update wins, reload and reevaluate; cancelled/completed journeys are skipped. Material alert changes are claimed by logical alert identity before publishing to SNS. Replays never publish to the real notification channel. Duplicate delivery is possible following ambiguous publish outcomes.

## 10. Errors and concurrency

```json
{
  "error": {
    "code": "VERSION_CONFLICT",
    "message": "Journey changed. Fetch the latest status and retry.",
    "request_id": "req_demo_17",
    "retryable": true
  }
}
```

| HTTP | Typical code | Client behaviour |
|---|---|---|
| 400 | INVALID_REQUEST | Fix invalid JSON or missing parameters |
| 401 | UNAUTHENTICATED | Supply valid credential |
| 404 | NOT_FOUND | Resource absent or not owned by caller |
| 409 | VERSION_CONFLICT / OPTION_EXPIRED / IDEMPOTENCY_CONFLICT | Refresh; do not blindly retry stale mutation |
| 422 | INVALID_CONNECTION | Explain timetable/station mismatch |
| 429 | RATE_LIMITED | Back off; respect Retry-After if supplied |
| 503 | DATA_UNAVAILABLE | Show existing cached view, if any; retry later |
| 500 | INTERNAL_ERROR | Generic message and request ID, no stack trace |

External provider outage does not necessarily mean an HTTP error: when usable cached data exists, return 200 with explicit stale/unknown status.

## 11. Implementation handoff

| Module | Owns | Consumes |
|---|---|---|
| Railway adapter + AWS handlers | Normalized snapshots, dated search, persistence, monitoring, alert claims | Decision core input/output |
| Decision core + navigation | Risk/transfer/rescue results, route and feedback rules | Normalized snapshots, passenger profile, station graph |
| Frontend | Matching TypeScript models, forms, dashboard, route/voice, offline cache | REST contracts and stable enum values |

Build order: direct search → create/get journey → interval assessment → scheduled monitoring and alert policy → Plan B → navigation → prototype extensions. Use synthetic fixtures first so frontend and core development do not exhaust provider quota.

**Contract acceptance tests**

- Both trains delayed; dashboard recalculates buffer using both updated timestamps.
- Missing platform or stale source produces explicit unknown/limited evidence.
- Midnight crossover; run identities and absolute times preserved.
- Replay response cannot be mistaken for a live response.
- Outdated version cannot overwrite a new itinerary.
- Duplicate creation retry returns same journey, not a second monitor.
- Other owner's journey inaccessible; share token is read-only and expires immediately by application check.
- Inaccessible/unverified paths cannot be returned as verified routes.
- Alternative service not presented as a confirmed ticket; simulated porter not presented as real.
- Monitor can update a journey when the browser is closed.

Contract changes require simultaneous updates to backend validation, frontend types and fixtures. Optional features must not block the core journey flow.

> These endpoints and examples are design specifications, not claims of deployed functionality. Authentication, route coverage, availability integrations and calibrated risk require implementation and testing.

## Implemented backend handoff — 19 December 2026

This section takes precedence over earlier proposed features.

### Implemented routes

| Method | Route | Purpose |
|---|---|---|
| GET | /v1/trains/search | Timetable train discovery |
| GET | /v1/journeys/search | Ranked two-leg connection candidates |
| POST | /v1/journeys | Create tracked journey |
| GET | /v1/journeys/{id} | Retrieve current dashboard |
| PATCH | /v1/journeys/{id} | Update journey lifecycle |
| GET | /v1/journeys/{id}/rescue | Plan B recommendations |
| GET | /v1/replay/scenarios | Deterministic scenario catalog and steps |
| GET | /v1/navigation/route | Simulated accessible station routing |

### Verified replay queries

- Train search: `from=KYN&to=BBB&date=2026-12-18&data_mode=REPLAY`
- Connection search: `from=AAA&to=BBB&date=2026-12-17&data_mode=REPLAY`
- Station navigation: `station=KYN&from_platform=2&to_platform=7&data_mode=REPLAY`
- Accessible navigation: append `avoid_stairs=true`

For the guided monitoring demo, use the supported request in
`data/scenarios/journey_request.json`.

Arbitrary timetable search candidates are previews and are not
guaranteed to have corresponding replay monitoring fixtures.

### Frontend requirements

- Generate a secure random guest bearer token and persist it locally.
- Use a unique Idempotency-Key for each journey creation.
- Render backend risk assessments without independently recalculating risk.
- Display times in IST and convert duration seconds into readable units.
- Display unknown values explicitly; never replace null with zero.
- Label replay, cached timetable, and live evidence distinctly.
- Never display an uncalibrated missed-connection percentage.
- Always display ticket availability and navigation verification caveats.
- Pause dashboard polling when offline or when the tab is hidden.
- Handle 401, 404, 409, 422, 429 and 503 responses gracefully.

### Verified capabilities and limitations

- AWS EventBridge, Lambda, DynamoDB and SNS monitoring has passed
  an end-to-end cloud replay workflow.
- Replay uses synthetic railway observations.
- The real timetable index provides schedule candidates, not verified
  operating dates or available tickets.
- Live two-leg cloud monitoring remains unverified and disabled.
- Station navigation is simulated, not physically validated.
- Actual railway ticket purchases and real porter dispatch remain outside the MVP.
- Raw and derived third-party datasets are not distributed until
  permissions and licensing are established.

## Final MVP backend extensions

These implemented extensions supersede earlier proposed-only contracts.

| Method | Route | Purpose |
|---|---|---|
| POST | /v1/journeys/{id}/switch | Replace monitored replay connection |
| POST | /v1/journeys/{id}/porter-bookings | Create simulated porter assistance |
| GET | /v1/journeys/{id}/porter-bookings/{booking_id} | Retrieve assistance status |
| POST | /v1/journeys/{id}/porter-bookings/{booking_id}/verify | Verify demo pickup OTP |
| PATCH | /v1/journeys/{id}/porter-bookings/{booking_id} | Complete or cancel assistance |
| POST | /v1/journeys/{id}/share | Create expiring read-only access |
| DELETE | /v1/journeys/{id}/share/{share_id} | Revoke family access |
| GET | /v1/shared/journey | Retrieve restricted shared dashboard |
| POST | /v1/journeys/{id}/feedback | Submit unverified passenger observation |

### Integration rules

- Switch requests contain `option_id` and `expected_version`.
- Rescue responses contain `journey_version`, `data_mode`,
  and train-specific alternative identifiers.
- Switching supports replay alternatives only.
- A repeated switch using an outdated version returns HTTP 409.
- Switching changes monitoring, not railway reservations.
- Porter requests contain `option_id` and `expected_version`.
- Porter assistance is explicitly simulated.
- One demo assistance booking is allowed per journey.
- Creation returns `demo_otp` once for demonstration purposes.
- OTP verification expires after ten minutes and allows at most five attempts.
- Assistance status transitions are CONFIRMED, IN_PROGRESS,
  COMPLETED, CANCELLED, EXPIRED or UNAVAILABLE.
- Sharing requests contain `expires_in_seconds` (60 to 86400).
- Share credentials are returned on creation only.
- Shared access uses a separate bearer token and is read-only.
- The share token should be placed in a URL fragment, not a query string.
- Feedback requires an Idempotency-Key header.
- Feedback fields include `type`, `station_code`, `observed_at`,
  and either `duration_seconds` or `condition`.
- Feedback remains PENDING_REVIEW and does not automatically
  change risk calibration or station routing.

### Release verification

- 592 local automated tests passed.
- Ruff checks passed.
- SAM template validation passed.
- Final AWS deployment completed successfully.
- All 19 cloud product integration checks passed.
- EventBridge successfully continued monitoring a switched journey.
- Cloud smoke test journey monitoring was cancelled after verification.
- Live railway operation remains disabled; the verified MVP uses REPLAY.
- Real timetable redistribution and physical navigation validation remain pending.
