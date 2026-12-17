# FogMode — System Architecture

**Know before you miss.** | AWS Winter Hacks 2026

FogMode is a connection-protection system for two-leg railway journeys. It combines uncertain train-running information with passenger-specific transfer estimates to identify a threatened connection, decide when to alert, recommend a practical intervention, and recover with the next feasible service.

> **Status:** Proposed implementation architecture. AWS Lambda–DynamoDB connectivity and three RailRadar endpoints have been tested; the complete system, algorithms, deployment and performance have not yet been implemented or validated.

## 1. Design goals

- **Predict:** assess both trains, not just the delay of the first.
- **Prepare:** explain the risk early enough for the passenger to act.
- **Navigate and assist:** evaluate a suitable station route and assistance before recommending either.
- **Recover:** offer a viable alternative when the original connection cannot reasonably be made.
- **Degrade gracefully:** distinguish fresh observations, predictions, cached information and unknown values.

The core design principle is that a connection is not safe simply because the next train departs after the first one arrives. A passenger also needs enough time to alight, walk, navigate the station and board.

## 2. High-level architecture

```mermaid
flowchart TB
    P["Passenger PWA<br/>React + TypeScript + Leaflet"]
    API["Amazon API Gateway"]
    J["Journey API Lambda"]
    EB["Amazon EventBridge<br/>Scheduled monitoring"]
    M["Monitor Lambda<br/>Fetch and normalize train updates"]
    RR["RailRadar API"]
    DDB[("Amazon DynamoDB<br/>Journeys, snapshots, alerts, bookings")]
    S3[("Amazon S3<br/>Delay statistics, station graphs")]
    R["Decision core<br/>Risk + alert timing"]
    N["Transfer routing<br/>Personalized travel time"]
    C["Rescue and Plan B"]
    SNS["Amazon SNS<br/>Connection notifications"]
    CW["Amazon CloudWatch"]

    P <-->|HTTPS JSON| API
    API <--> J
    J <--> DDB
    J --> R
    EB --> M
    M <-->|Quota-aware requests| RR
    M <--> DDB
    M --> R
    R <--> N
    R --> C
    N --> S3
    R --> S3
    C --> DDB
    C -.->|Candidate lookup| RR
    R --> DDB
    R -->|Material risk transition| SNS
    SNS -->|Confirmed subscription| Recipient["Passenger notification channel"]
    M -.-> CW
    J -.-> CW
```

The diagram shows logical modules, not a separate Lambda for every box. The risk, transfer and rescue modules are shared Python code executed by the journey and monitoring handlers. The PWA retrieves status via the API; SNS sends alerts through a separate confirmed notification channel.

## 3. Technology and AWS responsibilities

| Component | Technology | Responsibility |
|---|---|---|
| Web client | React, TypeScript, Vite, Tailwind | Journey entry, risk dashboard, map, rescue choices |
| Map and voice | Leaflet, GeoJSON, Web Speech API | Route visualization and spoken instructions; browser support checked at runtime |
| Offline client | Service worker, IndexedDB | Cache itinerary, route and last-known status with timestamps |
| API | Amazon API Gateway + Python Lambda | Journey operations, search, risk results, feedback |
| Monitoring | Amazon EventBridge + Lambda | Periodically evaluate active journeys independently of the client |
| State | Amazon DynamoDB | Journey state, train snapshots, alert deduplication, booking state |
| Assets | Amazon S3 | Versioned station graphs and processed delay statistics |
| Notifications | Amazon SNS | Deliver material risk alerts through a configured, confirmed channel |
| Observability | Amazon CloudWatch | Structured logs, errors, freshness and quota metrics |
| Deployment | AWS SAM | Repeatable infrastructure and function deployment through Git |

**Deployment target:** the existing shared AWS project in `ap-southeast-2`. Reconcile the manually created health-check resources with the SAM stack; do not recreate or delete them blindly.

## 4. Connection monitoring: event-driven execution

```mermaid
sequenceDiagram
    participant P as Passenger
    participant A as API Lambda
    participant D as DynamoDB
    participant E as EventBridge
    participant M as Monitor Lambda
    participant T as RailRadar
    participant R as Decision Core
    participant S as SNS

    P->>A: Register two dated train legs and transfer station
    A->>D: Store journey and next evaluation time
    A-->>P: Journey ID and initial assessment
    E->>M: Scheduled monitoring tick
    M->>D: Query due active journeys and cached snapshots
    opt Refresh due and quota available
        M->>T: Fetch distinct train runs
        T-->>M: Timings, platforms, provenance, timestamps
        M->>D: Store newer normalized snapshots
    end
    M->>R: Evaluate both trains and passenger transfer
    R->>D: Persist assessment and next evaluation time
    opt Material risk change or actionable deadline crossed
        M->>D: Claim pending alert using idempotency key
        M->>S: Publish alert
        M->>D: Record publish outcome
    end
    P->>A: Retrieve latest journey status
    A-->>P: Risk, reasons, freshness and recommended action
```

Monitoring is **adaptive**: a shared scheduler checks which journeys are due, with faster refresh near a threatened interchange and slower refresh far from the station. Source refresh cadence is budget-aware and train-run snapshots are shared across passengers. A completed or cancelled journey is no longer monitored.

## 5. The decision engine

### 5.1 Available versus required transfer time

Let:

- `A`: expected arrival of the inbound train at the interchange.
- `D`: expected departure of the outbound train from that station.
- `T`: estimated transfer duration, including alighting, walking, stairs/lifts, locating the coach and a boarding margin.

```text
Available time = D - A
Connection buffer = D - A - T
Latest feasible arrival = D - T
```

Use absolute dated timestamps in UTC for calculation and display in IST; overnight journeys and trains starting on different dates must not be compared as time-of-day strings.

### 5.2 Uncertainty is a first-class input

A positive point-estimate buffer does not guarantee success. FogMode will evaluate a distribution or range of possible buffers using:

- Arrival and departure estimate uncertainty, conditioned on recent observations where historical data supports it.
- Historical delay variability by train, interchange and season.
- Update age, reported versus predicted provenance and missing fields.
- Transfer-time variability based on station layout and passenger profile.

For validated empirical samples, estimate the missed-connection risk as the fraction of scenarios in which `D - A - T <= 0`. Use paired or conservative scenarios where the two trains may share disruption; do not assume independence automatically. Historical total delays are not added on top of an already delayed live ETA: estimate remaining delay changes or use a clearly labelled schedule-based fallback.

If evidence is insufficient, return a conservative range or qualitative **UNKNOWN / INSUFFICIENT DATA** assessment rather than invent a precise probability. Numeric confidence, if implemented, must be calibrated and kept distinct from connection risk.

### 5.3 Intelligent alert timing

The alert policy combines severity, remaining time, freshness and whether a meaningful action is still available.

- Notify on material escalation, a significant platform change, or an approaching intervention deadline.
- Explain the contributing factors and show the last update time.
- Use hysteresis and cooldowns to avoid repeated messages near a threshold; allow meaningful escalation to bypass cooldowns.
- Persist an alert key derived from journey, risk transition/version and reason; conditional writes reduce duplicate publishes.
- Track **pending / published / failed** separately. Retrying after an ambiguous SNS outcome can still duplicate a delivery; do not claim exactly-once notifications.

Initial risk thresholds and timing windows will be configurable and tested, not presented as measured accuracy.

### 5.4 Rescue and last safe decision

Compare the original transfer with suitable guided navigation, confirmed porter assistance and alternative services. For each action estimate transfer range, setup lead time, accessibility and availability. Recommend the action that preserves a feasible buffer without unsafe rushing.

A porter request deadline depends on when the passenger needs assistance and the estimated setup lead time; it is not the same as the latest feasible train arrival.

**Illustrative scenario (not a measured result):**

| Option | Available | Required | Buffer |
|---|---:|---:|---:|
| Unguided transfer | 12 min | 16 min | -4 min |
| Guided transfer | 12 min | 10 min | +2 min |
| Guided + confirmed assistance | 12 min | 8 min | +4 min |

These numbers illustrate the decision logic only. Positive buffers require uncertainty checks; a simulated porter is not a real confirmed service. If no safe intervention remains, recommend Plan B.

Plan B searches onward services, filters by achievable boarding time and date, checks status when available, and ranks by feasibility and destination arrival. It does not imply seat availability or ticket validity, and switches the monitored itinerary only after the passenger confirms.

## 6. Station intelligence

- Represent platform access points, walkable paths, stairs, usable lifts and footbridges as a level-aware pedestrian graph.
- Weight edges by estimated walking time, distance, passenger mobility/luggage and known closures. Run Dijkstra or A* over permitted edges.
- Use station-specific coach formation as a relative position hint, not exact physical coordinates. Only map coach stopping offsets where validated; otherwise route to the platform and show the formation separately.
- Use manual landmark/checkpoint confirmation when indoor location is unavailable and browser speech synthesis for step-by-step directions.
- Treat crowdsourced closure and walking-time reports as timestamped evidence; aggregate only credible/sufficient samples and avoid automatic unsafe rerouting.

**Initial coverage: Kalyan Junction (KYN).** Extracted OSM data includes five platform polygons and 31 pedestrian line features. Exact shared-coordinate analysis revealed disconnected components; join or supplement only with verified pedestrian connections. Geometric intersections across different levels are not necessarily walkable. Do not route across tracks or assume an accessible route exists.

## 7. Data architecture and evidence

| Source | Verified or proposed use | Known constraint |
|---|---|---|
| RailRadar live endpoint | Tested train 12919: delays, expected timings, platform, timestamp and provenance | Predictions and assignments can change; provider coverage is not guaranteed |
| RailRadar between-stations endpoint | Tested NDLS–CNB: 29 scheduled services for 18 Dec 2026 | Sample is timetable-only; not ticket or live confirmation |
| RailRadar coach endpoint | Tested 12919 at NDLS: station-specific formation and berth layout | Relative coach order, not physical stopping coordinates |
| Team timetable CSV | Offline search and test fixtures after cleaning | Outdated records, missing operating days; current schedules take precedence |
| Historical train-run CSV | Sample 12919: 87,986 records, Jan 2020–Aug 2026 | Duplicates, unreported/missing values, timetable drift and unverified original provenance |
| OpenStreetMap GeoJSON | KYN platform and pedestrian features | Incomplete accessibility and route connectivity; ODbL attribution required |
| Passenger feedback | Proposed transfer calibration and station conditions | No validated production feedback yet |

Normalize external responses into one internal contract with train-run identity (`train_number + origin_start_date`), station, scheduled/expected timestamps, data provenance, `source_updated_at`, `fetched_at` and nullable fields. Older responses must not replace newer observations. Missing delay is not zero; missing platform is not a confirmed assignment.

Use a provider adapter with **LIVE**, **CACHED** and **REPLAY** modes. A historical replay injects timestamped snapshots into the same decision pipeline as live data; the UI clearly identifies replay. Do not silently mix simulated and real observations.

### Data ownership and storage

Store only permitted source material; document attribution, dataset version and preprocessing. Raw third-party datasets stay out of the public repository until redistribution rights are confirmed. Publish reproducible scripts and approved small fixtures instead.

The verified RailRadar account shows 500 requests per month and 30 per minute. Track actual rate-limit headers, cache per train run, deduplicate refreshes, cap active live monitoring and stop external requests when quota is exhausted. A valid-key request can consume quota even when it fails. No continuous unrestricted polling.

## 8. Proposed persistence and API boundaries

| Logical record | Key / access pattern |
|---|---|
| Journey | `journey_id`; owner, legs, passenger profile, latest risk, lifecycle state, next evaluation time |
| Train snapshot | `train_number#origin_start_date`; latest normalized snapshot and freshness |
| Active monitoring index | Active status + next evaluation time; queries due journeys |
| Alert record | Journey ID + alert key; pending/published/failed and timestamps |
| Porter booking | Booking ID; journey, assignment and OTP verification state |
| Feedback / sharing | Report ID or opaque share-token hash; consent, expiry and revocation |

DynamoDB keys and indexes will be finalized against access patterns before implementation; use application-level expiry checks rather than treating asynchronous TTL deletion as an authorization boundary.

| Method | Proposed endpoint | Purpose |
|---|---|---|
| GET | `/trains/search` | Search station-to-station services |
| POST | `/journeys` | Create a two-leg journey |
| GET | `/journeys/{id}` | Read monitoring state and latest assessment |
| GET | `/journeys/{id}/rescue` | Evaluate interventions and Plan B |
| POST | `/journeys/{id}/switch` | Confirm an alternate connection |
| GET | `/stations/{code}/graph` | Retrieve supported station graph |
| POST | `/journeys/{id}/porter-bookings` | Request prototype porter assistance |
| POST | `/journeys/{id}/feedback` | Report station conditions or transfer duration |
| POST | `/journeys/{id}/share` | Create or revoke read-only access |

These are design-level contracts, not currently deployed endpoints.

## 9. Reliability, security and observability

| Failure or risk | Intended behaviour |
|---|---|
| Rail API timeout, quota exhaustion or 429 | Bounded retries/backoff; serve last-known snapshot with age, reduce confidence, stop quota-exhausted requests |
| Missing platform or map | Conservative transfer estimate or explicit unknown; no invented route |
| Duplicate/out-of-order events | Conditional state updates, version checks and idempotent alert keys |
| Notification failure | Persist outcome, retry within useful time window, expose current alert in the app |
| Poor passenger connectivity | Cache itinerary/map/route and mark last-known data; do not pretend offline updates are live |
| Scheduled invocation failure | Bounded retry policy; optionally configure SQS dead-letter handling and Lambda failure destination if scope permits |

Keep provider credentials server-side (parameter/secret storage with scoped IAM), never in frontend bundles, commits or logs. Use authenticated journey ownership checks; consent-based expiring read-only sharing; hashed short-lived OTPs with attempt limits. Use HTTPS and least-privilege roles. Minimize storage of passenger information; do not expose contact details through shared links.

CloudWatch logs should include correlation ID, journey ID, source freshness, assessment version, reason codes and invocation outcome, excluding secrets and unnecessary personal details. Track stale-data frequency, API requests, evaluation latency and alert publish failures.

## 10. Validation and delivery plan

| Priority | Delivery scope |
|---|---|
| P0 — Core | Two-leg registration, live/cached monitoring, risk assessment, explainable alerts, next feasible service |
| P1 — Differentiation | Smart planner, last safe decision, KYN navigation, rescue ranking, simulated porter workflow |
| P2 — Extensions | Offline mode, feedback-based refinement, consent-based family sharing |

Test unit-level time arithmetic (including midnight), risk ranges, missing observations, alert cooldown and graph routing; integration-test scheduler-to-Lambda-to-DynamoDB/SNS flow with controlled snapshots. Replay on held-out dates and evaluate missed-connection recall, false-alert rate and warning lead time against known or explicitly synthetic transfer outcomes. Report sample sizes, assumptions and observed results, not invented benchmarks.

A reproducible demonstration should show a delayed inbound train, a risk escalation with its explanation, a revised transfer route or intervention, and a fallback service if the original connection becomes infeasible. Any replay, simulated porter or unvalidated station segment is labelled on-screen.

## 11. Repository boundaries

```text
FogMode/
├── frontend/                 # Passenger experience and offline cache
├── backend/
│   ├── handlers/             # API and scheduled Lambda entry points
│   ├── railway/              # Provider adapter and normalization
│   ├── risk_engine/          # Risk, uncertainty, alerts and decision timing
│   ├── navigation/           # Pedestrian graph and transfer estimates
│   ├── services/             # Journeys, rescue, assistance and sharing
│   └── models/               # Shared domain contracts
├── data/                     # Approved fixtures and processed assets
├── infrastructure/           # Infrastructure support and deployment config
├── tests/                    # Unit and integration tests
├── docs/                     # Architecture, decisions, API and data notes
└── template.yaml             # Planned AWS SAM entry point
```

Keep the decision core independent of AWS and the provider so it can be tested locally and invoked by either handler. Deploy infrastructure through SAM; integrate features through reviewed, task-based pull requests.

## References

- [RailRadar API documentation](https://railradar.in/docs) · [Rate limits](https://railradar.in/docs/rate-limits)
- [Historical railway dataset](https://huggingface.co/datasets/yadavsaurabh/indian-railways-runs) — third-party source; provenance and redistribution under review
- [OpenStreetMap attribution and license](https://www.openstreetmap.org/copyright)
- [EventBridge scheduling](https://docs.aws.amazon.com/eventbridge/latest/userguide/eb-run-lambda-schedule.html) · [SNS email subscriptions](https://docs.aws.amazon.com/sns/latest/dg/sns-email-notifications.html)

---

**Architectural commitment:** Protect the connection, not merely track the train. Every recommendation must be explainable, uncertainty-aware and grounded in the data actually available.
