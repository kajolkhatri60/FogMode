# FogMode — Database Schema & Persistence Design

**Design v1 | DynamoDB + Amazon S3 | AWS Winter Hacks 2026**

FogMode has to remember a passenger's connection, share railway observations between passengers, and react to changes even when the passenger's phone is offline. Storage must support those decisions without repeatedly scanning tables or calling the railway provider.

> **Status:** Implementation specification, not a deployed schema. The existing journey table must be inspected before deployment. Example records are synthetic; retention periods, limits and scheduling policies are proposed engineering defaults.

Related: [Architecture](ARCHITECTURE.md) · [Decision algorithms](ALGORITHMS.md) · [API contract](API_CONTRACT.md)

## 1. The storage architecture

Three DynamoDB tables, with different responsibilities and lifetimes. S3 holds larger, versioned reference assets.

```text
   Passenger PWA  ──► API Lambda ──► Journey state
                         │              │
                         │              ├─ due-journey index
                         │              │
  EventBridge ──► Monitor Lambda ◄──────┘
                         │
                         ├─► Shared train cache ◄── Railway provider
                         │
                         ├─► S3 reference assets
                         │    station graphs / timetables / delay profiles
                         │
                         └─► Atomic state + alert write
                                    │
                              Journey activity
                                    │
                              alert retry index ──► SNS
```

| Resource | Stores | Why separate? |
|---|---|---|
| `fogmode-journeys` | Latest itinerary, risk and monitoring state | Dashboard reads are small and predictable |
| `fogmode-train-cache` | Latest normalized stop observations for a dated train run | Many journeys reuse the same train data; cache has independent expiry |
| `fogmode-activity` | Assessments of interest, alerts, rescue options, bookings, feedback, sharing, request deduplication, quota counters | Records grow independently and have different retention policies; no unbounded arrays in a journey |
| Private S3 bucket | Station graphs, timetable indexes, processed historical statistics | Larger immutable/versioned assets do not belong in operational database items |

**Why not SQL?** Our dominant queries have predictable identities and time ordering. DynamoDB directly serves these queries and supports atomic state changes. We are not using it to perform timetable joins or graph traversal: Python searches a prepared timetable index and computes graph routes. No graph database or extra analytics service is necessary for the first release.

**Why not put everything in one table?** A separate shared train cache avoids coupling provider update frequency to passenger data. Journey activity stays separate from the existing hash-key-only journey table without forcing a primary-key migration.

## 2. Start from the access patterns

| Application operation | Storage operation | Key / index |
|---|---|---|
| Read one passenger dashboard | Strongly consistent GetItem | journeys: `journey_id` |
| Update itinerary or risk | Conditional UpdateItem or transaction | journeys: `journey_id + version` |
| Find journeys due for evaluation | Query, repeated per shard | journeys: `DueIndex` |
| Reuse train observations | GetItem (or BatchGetItem for distinct runs) | train-cache: `run_key` |
| Claim provider refresh | Conditional UpdateItem | train-cache: `run_key` |
| Prevent duplicate API mutation | GetItem + transactional Put | activity: owner/path/idempotency key |
| Read alert history | Query by journey and alert prefix, newest first | activity: `PK + SK` |
| Publish a pending alert | Query then conditional claim | activity: `AlertDueIndex` |
| Revalidate rescue option | GetItem | activity: journey + option/version |
| Retrieve / revoke sharing link | GetItem / UpdateItem | activity: journey + share ID |
| Retrieve booking or verify OTP | GetItem / conditional UpdateItem | activity: journey + booking ID |
| Store transfer feedback | PutItem | activity: journey + report ID |
| Review station feedback (extension) | Query | activity: `FeedbackIndex` |
| Download supported station graph | Get S3 object by pinned version | station + graph version |
| Search dated trains | Python timetable index; cached provider lookup | S3 assets + activity cache |

No table scans on a passenger request or scheduled monitoring tick. Scans are reserved for controlled maintenance, migrations or offline audits.

## 3. Table 1 — Journey state

**Physical name:** `fogmode-journeys`  
**Partition key:** `journey_id` (String)  
**Sort key:** none  
**Capacity:** on-demand  
**TTL attribute:** `ttl_epoch` (Number; UTC Unix seconds)

The table supports a single authoritative document per journey. Keep two leg objects, their relevant normalized interchange snapshots, the passenger profile, the latest assessment and a compact latest-alert summary. The API response is a projection of this item, never a raw database dump.

| Attribute | Type | Purpose |
|---|---|---|
| journey_id | S | Random opaque identifier; primary key |
| schema_version | N | Storage format revision, initially 1 |
| owner_hash | S | SHA-256 digest of high-entropy guest token |
| version | N | Optimistic concurrency counter |
| legs | L of M | Exactly two dated legs, as specified in API contract |
| connection_station | S | Shared interchange station |
| passenger_profile | M | Mobility/luggage/familiarity preferences |
| status | S | ACTIVE, COMPLETED, CANCELLED |
| data_mode | S | LIVE, CACHED, REPLAY |
| assessment | M / NULL | Latest full API assessment |
| assessment_input_refs | M | Train cache revisions, source timestamps, graph and model versions |
| latest_alert | M / NULL | Small public alert summary |
| alert_episode | N | Changes only when policy begins a genuinely new alert episode |
| alert_policy_state | M | Prior risk band, active reason/deadline keys and cooldown timestamps |
| next_evaluation_at | S / NULL | UTC ISO timestamp for API output |
| monitor_pk | S (optional) | DueIndex shard; present only while active |
| monitor_due_at | N (optional) | Epoch seconds when work becomes claimable |
| lease_id, lease_until_epoch | S, N (optional) | Internal monitoring claim |
| monitor_until_epoch | N | Maximum monitoring lifetime, separate from physical retention |
| created_at, updated_at | S | UTC timestamps |
| ttl_epoch | N (optional) | Physical expiry after terminal state |

Example excerpt (nested leg and assessment structures abbreviated here; use the full API contract in implementation):

```json
{
  "journey_id": "j_demo_001",
  "schema_version": 1,
  "owner_hash": "sha256:<guest-token-digest>",
  "version": 4,
  "status": "ACTIVE",
  "connection_station": "KYN",
  "data_mode": "REPLAY",
  "alert_episode": 1,
  "next_evaluation_at": "2026-12-18T04:47:00Z",
  "monitor_pk": "ACTIVE#02",
  "monitor_due_at": 1797569220,
  "created_at": "2026-12-18T04:00:00Z",
  "updated_at": "2026-12-18T04:45:00Z"
}
```

### DueIndex — how EventBridge finds only relevant journeys

| Index | Partition key (S) | Sort key (N) | Projection |
|---|---|---|---|
| DueIndex | monitor_pk | monitor_due_at | KEYS_ONLY |

Use four fixed shards: `ACTIVE#00` through `ACTIVE#03`, derived from a stable hash of journey_id modulo 4. A single Lambda invocation tick queries all four with `monitor_due_at <= now`. Page through results under a bounded time/work budget; rotate shard order and retain a continuation if needed. Never rely on the first page alone.

GSI contents are eventually consistent. An index hit is only a candidate; re-read or conditionally claim the base item. Terminal journeys remove both index attributes. TTL is not used to stop active monitoring.

**Existing table:** before applying SAM, run `aws dynamodb describe-table --table-name fogmode-journeys --profile fogmode --query 'Table.{KeySchema:KeySchema,AttributeDefinitions:AttributeDefinitions,GSIs:GlobalSecondaryIndexes,Status:TableStatus}'`. Confirm the actual partition key and type. If it differs or has a sort key, adapt explicitly or create a versioned migration table; do not delete/recreate an existing table to force this model.

## 4. Table 2 — Shared train cache

**Primary key:** `run_key` (String); no sort key.  
**Capacity:** on-demand. **TTL:** `ttl_epoch`. No GSI.

Key format:

```text
LIVE#12919#2026-12-17
REPLAY#scenario-001#run-001#12919#2026-12-17
```

A live journey that falls back to cached data still uses the LIVE key namespace; CACHED is a response mode, not a different physical copy. Replay runs are isolated per execution, including synthetic clock and observations.

| Attribute | Type | Purpose |
|---|---|---|
| run_key | S | Namespace + train number + origin start date |
| schema_version | N | Format revision |
| revision | N | Increment when authoritative observations change |
| source | S | Provider/fixture identifier |
| stops | M | Keyed by `station_code#stop_sequence`; normalized snapshots from API contract |
| last_attempt_at, last_success_at | S / NULL | Request and successful refresh timestamps |
| refresh_after_epoch | N | Earliest permitted next provider request |
| refresh_lease_id, refresh_lease_until_epoch | S, N | Exclusive temporary fetch claim |
| last_error_code | S / NULL | Sanitized provider outcome |
| ttl_epoch | N | Expiry after the run is no longer relevant |

A stop stores scheduled, expected and actual arrival/departure, platform, status, separate timing/platform provenance, source timestamps and fetch timestamps. Keep field/source-specific observation timestamps internally if an adapter supplies them; do not overwrite a confirmed/observed field with older or weaker information merely because a response arrived later. Missing source timestamps must not be fabricated from fetch time.

```json
{
  "run_key": "REPLAY#scenario-001#run-001#12919#2026-12-17",
  "schema_version": 1,
  "revision": 8,
  "source": "SCENARIO_FIXTURE",
  "stops": {
    "KYN#8": {
      "scheduled_arrival": "2026-12-18T04:30:00Z",
      "expected_arrival": "2026-12-18T05:03:00Z",
      "actual_arrival": null,
      "platform": "2",
      "timing_provenance": "PREDICTED",
      "platform_provenance": "PREDICTED",
      "source_updated_at": "2026-12-18T04:44:00Z",
      "fetched_at": "2026-12-18T04:45:00Z"
    }
  }
}
```

This is a compact record excerpt, not a complete API snapshot. The adapter resolves stop identity before storage. For unknown stop sequence, only use a station-only unresolved key if the stop is unambiguous; do not merge ambiguous repeat visits.

**Refresh algorithm:** claim a run, reserve API quota, fetch outside a transaction, normalize, then update with a condition on the lease token and expected revision. A newer worker's successful claim fences out a late response. Failed calls record error/backoff but preserve the last successful observations. Freshness is computed at assessment time, never derived from TTL. Refresh claims use wall-clock time, not replay time.

Cap a cache item at an application limit of 250 KiB (measured after serialization with margin). Keep relevant route stops, not raw provider payloads or historical arrays. If full-route data cannot fit, design a per-stop cache revision rather than dropping required observations silently. For MVP, return missing evidence explicitly.

## 5. Table 3 — Journey activity and operational records

**Primary key:** `PK` (String) + `SK` (String).  
**Capacity:** on-demand. **TTL:** `ttl_epoch`.

Items with the same journey partition key are related but individually readable and independently expirable. Use a distinct `entity_type` and `schema_version` on every item.

| Entity | PK | SK | Important attributes |
|---|---|---|---|
| Assessment milestone | JOURNEY#id | ASSESS#UTC#assessment_id | risk, reasons, input revisions, policy/model versions |
| Alert/outbox | JOURNEY#id | ALERT#UTC#alert_id | episode, dedup identifiers, payload, publish state, due time, lease |
| Rescue option | JOURNEY#id | OPTION#version#option_id | action, alternative leg, feasibility, assessed version, expiry |
| Route | JOURNEY#id | ROUTE#route_id | journey version, graph version, steps or object reference, ETA, endpoint precision |
| Booking | JOURNEY#id | BOOKING#booking_id | mode, state, expiry, booking_version, OTP verifier and attempts |
| Feedback | JOURNEY#id | FEEDBACK#report_id | station, graph version, route/edge, type, observed time, duration or condition, review status |
| Share | JOURNEY#id | SHARE#share_id | secret hash, scope, expiry, revocation |
| API idempotency | IDEMP#owner_hash | REQ#hash(method + canonical path + key) | request hash, resource journey_id, outcome/status, encrypted secret response if needed, expiry |
| Provider quota | QUOTA#provider | PERIOD#verified-billing-period or MINUTE#UTC-minute or PACER | reserved count, limit, period end, next allowed reservation |
| Search cache | SEARCH#hash(canonical query + source + namespace) | RESULT | bounded results, freshness and source timestamp |

Use canonical, unambiguous encoding of key components (escape delimiters; canonical JSON for compound digests). Timestamps embedded in sort keys use fixed-width UTC strings. IDs are random unless a deterministic deduplication key is explicitly required.

**Assessment history:** keep the latest assessment inline. Write a milestone record only for initial, materially changed or terminal assessments, not on every monitor tick; this preserves replay/debug evidence without a growing document. Reproduction requires the source observations actually used, persisted in bounded milestone data or a versioned permitted S3 fixture; revision IDs alone are not enough if later overwritten. Record the policy and graph versions.

### Activity indexes

| Index | Partition key | Sort key | Use |
|---|---|---|---|
| AlertDueIndex (core) | alert_due_pk (S) | alert_due_at (N) | Find pending/retryable alert candidates by due time |
| FeedbackIndex (extension) | feedback_pk (S) | feedback_sk (S) | Review reports by station + review state, ordered by observed time/id |

Both use KEYS_ONLY projections. Alert shards: `ALERT#00` through `ALERT#03`, hash of journey ID. Feedback index attributes exist only on reviewable/retained feedback items with the format `STATION#KYN#PENDING_REVIEW` and `UTC#report_id` (or ACCEPTED for approved calibration data); do not implement the index until feedback review is built.

History pagination: Query by journey + `begins_with(SK, "ALERT#")`, descending order. Return an opaque signed cursor bound to owner, resource and query, not an unrestricted DynamoDB key. Apply expiry checks even if expired rows still exist.

## 6. Transaction boundaries — when trains and passengers change simultaneously

### A. Journey creation

1. Normalize and validate both legs. Load usable snapshots and run the first assessment.
2. In one transaction: conditionally create journey, initial assessment milestone, idempotency outcome and any eligible initial outbox alert.
3. Return the committed resource. If a retry uses the same key and canonical body, return the stored response; a changed body returns 409.
4. The guest token identifies the owner; no passenger token or provider key in persisted response or logs.

### B. Scheduled assessment

```text
Query due index
    -> claim ACTIVE journey (lease token + expiry)
    -> reuse/refresh both train runs
    -> assess route, buffer, uncertainty and next action
    -> conditional transaction:
         journey.version == original_version
         journey.status == ACTIVE
         lease_id == my_lease AND lease_until_epoch > wall_now
         update journey / release lease / set next due time
         put milestone if meaningful
         put PENDING alert if a new logical episode qualifies
    -> dispatch alert via separate claim
```

Claim only if genuinely due and no unexpired lease exists; move monitor_due_at to the lease expiry so a crashed worker becomes claimable again. Renew leases conditionally if necessary; bound work to Lambda's remaining time. Lease-only housekeeping does not increment the public version. Each committed public journey update increments it; a passenger mutation invalidates an old lease and recomputes due time. Never execute external requests inside a DynamoDB transaction.

If another worker wins a write or the passenger changes/cancels their journey, reread and reevaluate or stop. Do not retry the old computed result against a newer version. At monitor_until_epoch, transition the journey to terminal status with a recorded reason; remove due keys and set retention TTL.

Replay uses the fixture's simulation clock for assessments, but the scheduler, leases, TTL, security expiry and quota logic use real operational time. A replay cannot update live cache keys or publish to a real notification recipient.

### C. Switch connection / route / porter booking

For a mutation involving a rescue option, read the option with the exact expected version, verify it is still valid/available, then transactionally change journey and relevant activity records. Never let a stale option overwrite newer legs. The API contract's 409 is the expected client behaviour.

Route previews do not change journey state; store route artifacts with the graph and journey version they were derived from. A new platform or itinerary invalidates old route recommendations.

For booking, guard concurrent requests with an active-booking pointer on the journey and a transaction that creates the booking only if the pointer is absent or has been explicitly released. Verify OTP and increment failed attempts using booking_version conditional writes; terminal/cancelled states cannot be restarted. Booking state is simulated until real provider integration exists.

## 7. Outbox — reliable alerting without duplicate intent

Writing a risk assessment and publishing SNS independently creates a failure gap: a crash after the database write could lose an alert. Put the new alert record in the same transaction as the assessment. The scheduled monitor (or a bounded separate dispatcher) queries AlertDueIndex even if no journeys are due.

```json
{
  "PK": "JOURNEY#j_demo_001",
  "SK": "ALERT#2026-12-18T04:45:00Z#al_demo_01",
  "entity_type": "ALERT",
  "schema_version": 1,
  "alert_id": "al_demo_01",
  "assessment_id": "a_demo_004",
  "episode": 1,
  "type": "RISK_ESCALATED",
  "risk_level": "HIGH_RISK",
  "message": "Your transfer window is tight. Review rescue options.",
  "created_at": "2026-12-18T04:45:00Z",
  "publish_status": "SUPPRESSED",
  "suppression_reason": "REPLAY_MODE",
  "attempt_count": 0
}
```

A live eligible alert starts PENDING with due index keys; replay alerts use SUPPRESSED and are never indexed for publishing.

- Derive alert_id and its timestamp from the persisted policy episode/transition, not the polling attempt. A repeated trigger must resolve to the same primary key. Advance the episode only for new escalation, material recovery, newly actionable reason or crossed action deadline according to policy.
- Dispatcher claims with conditional lease; move due time to lease expiry, then revalidate current journey status, alert relevance/expiry, and data mode. Suppress obsolete alerts rather than notify about a superseded connection.
- Publish outside the transaction. On success mark PUBLISHED and remove due keys; on retryable failure retain PENDING or FAILED with next retry due and bounded exponential backoff. Terminal failures remove due keys. Persist attempt count, last error code, next retry, useful-until time and provider message ID when known.
- Update journey.latest_alert only if it is still the same alert_id, incrementing journey version if its public summary changes. A failed summary update is repairable from the outbox; never republish just to repair the summary.
- SNS acceptance is not confirmed delivery. An ambiguous publish followed by retry can duplicate delivery; revalidation minimizes but cannot eliminate races with cancellation. Prefer no stale message once it is known to be obsolete. No exactly-once claim.

## 8. Quota-aware provider access

The observed free plan allows 500 requests/month and 30/minute. Use configured limits, not a hard-coded provider billing calendar. Verify the actual reset period before enabling live mode; if unknown, use a conservative manually configured budget period.

A quota reservation transaction increments the applicable minute and billing-period counter only if both are below their configured limits. Also conditionally advance a shared PACER item with a minimum 2.1-second gap between reservations while the limit is 30/minute; this avoids bursts across adjacent minute boundaries. Fetch promptly after reservation; provider rate-limit headers and 429 responses remain authoritative. Use distinct counter keys and conditionally initialize missing counters. Reserve **before** every external attempt, including retries and searches; do not refund ambiguous failures. A global shared ledger prevents independent Lambdas spending the same allowance. Keep all provider callers behind this adapter.

Cache refreshes are shared per run, search results are cached by normalized input, and user polling reads DynamoDB rather than calling RailRadar. At most 250 two-train refresh pairs fit in 500 requests even before searches or retries; continuous live monitoring is not viable on this quota. Limit concurrent live journeys, reserve demo capacity and use labelled replay for repeatable testing. On 429/quota exhaustion: no key/account rotation to bypass the limit; serve permitted stale data, mark uncertainty and defer refresh. If a fetch crashes after reservation, count it conservatively.

## 9. Reference assets in S3

Use one private environment-specific bucket. Enable versioning and encryption; block public access. Clients retrieve only authorized supported asset projections through the API; no public raw-history bucket.

```text
reference/
  stations/KYN/v1/graph.json
  stations/KYN/v1/manifest.json
  timetables/v1/departures_by_station.parquet
  timetables/v1/metadata.json
  delay_profiles/v1/statistics.parquet
  delay_profiles/v1/metadata.json
  manifests/current.json
fixtures/
  scenario-001/v1/events.json
```

Each immutable manifest records source/attribution, content hash, schema version, processing date, coverage and validation status. Station graph records contain directed edges, levels, permissions and verification. Timetable index uses dated service identity and searchable station/boarding order; historical delay statistics are processed offline and must not be misrepresented as live observations.

The monitor pins graph/model/timetable versions for an evaluation and records them in the assessment. Roll forward by publishing a new immutable version and atomically changing the manifest pointer only after validation. No unlicensed raw third-party datasets in Git or public assets. Initial KYN availability and coach positioning remain subject to physical validation.

## 10. Security, retention and size boundaries

| Record | Proposed operational retention |
|---|---|
| Active journey | No TTL until terminal; bounded monitoring deadline enforced by worker |
| Completed/cancelled journey | 7 days after terminal state |
| Train cache | 72 hours after last relevant run end (refresh expiry is independent) |
| Milestones, alerts, routes, bookings | 7 days after creation/terminal event as appropriate; extend pending records until terminal |
| Feedback | 30 days for review; retain only authorized de-identified aggregate statistics thereafter |
| Rescue option | At most 15 minutes; also invalid when journey version changes |
| Share | User-selected 60–86400 seconds; deny on expiry or revocation immediately |
| Idempotency result | 24-hour retry window; outside it clients must not assume replay safety |
| Quota/search cache | Counter until period end + 48 hours; search result according to provider freshness, TTL after usefulness |

Retention settings are configurable and must be aligned with provider permissions and operational policy. TTL is numeric Unix seconds and applies per item; expired items may remain physically present, so the application enforces expiration independently. Deleting a journey does not cascade into another table. Explicit owner-requested erasure requires an enumerated child-record cleanup and idempotency-result cleanup (query the owner's IDEMP partition and match resource journey_id); deny access first, then delete originals and child items with retry/audit. Backups expire under separate retention policy.

**Access control**

- Require high-entropy guest bearer token over HTTPS; derive owner_hash server side. Database reads check ownership; do not use a user-provided owner hash as authentication.
- Share tokens encode opaque journey ID, share ID and random secret. Store only its hash in the SHARE item; compare in constant time. Strong-read share + journey, verify expiry/revocation and return only the allowlisted shared view. Revocation prevents subsequent authorized reads; an already in-flight response can finish.
- OTP uses keyed HMAC with server-held secret, booking-specific context and expiry (short digits are not safely protected by a plain hash). Limit attempts and never log/dump OTPs. Remove verifier on success or terminal state.
- API idempotency must return the original HTTP result for the same owner/path/key/body during its retry window, including the original share creation response. For share creation, encrypt the response's token using a server-side encryption key and expire that replay copy no later than the share expiry; deny replay after revocation/expiry. No ordinary GET returns the token. This is a deliberate clarification of the contract's one-time logical creation response.
- Guest authentication is the MVP approach, not a full account system. Production accounts/recovery and passenger-managed notification verification can be added separately. Use scoped IAM for API, monitor and dispatcher actions; only the provider adapter receives the API secret. Encrypt data at rest; sanitize logs. Confirm SNS recipient consent before real passenger notifications.
- Keep journey and activity records bounded (target < 32 KiB common journey item, hard application cap 250 KiB per item; compact or use S3 references rather than store oversized geometry/history). DynamoDB item size is limited to 400 KB. Use Decimal for non-integer Python values written through boto3, explicit null for missing values, and UTC timestamps for API output.

## 11. Infrastructure and production readiness

| Configuration | Proposed initial setting |
|---|---|
| AWS Region | Existing shared project ap-southeast-2 |
| Capacity | PAY_PER_REQUEST; define/configure budgets and monitor throttling |
| Recovery | Enable PITR for durable journey/activity tables before production data; cache is rebuildable |
| Protection | Deletion protection on durable production tables; SAM retention policies; no destructive automatic migration |
| Observe | Monitor due lag, lease conflicts, stale-data rate, quota use, conditional-write failures, throttled requests, alert backlog and age |
| Environments | Isolated dev/demo and production resources/credentials; fixtures and simulated tokens not shared with production |

Deploy in order: confirm existing table → add DueIndex and TTL → create train cache and activity tables + AlertDueIndex → private S3 assets → grant scoped IAM → integration tests → enable scheduled monitor. Wait for indexes to become ACTIVE before depending on them. Existing manually created health-check table should be referenced by configuration until a controlled infrastructure import or migration is planned. All new resource names should be environment configurable. Do not create resources twice or run an unreviewed deployment.

Maintain repository functions for each access pattern; handlers call them instead of spreading DynamoDB expressions throughout the decision engine. Keep pure calculation modules independent of AWS. Use a schema_version and backwards-compatible readers before changing deployed item shapes.

## 12. Acceptance tests before enabling monitoring

| Scenario | Expected invariant |
|---|---|
| Two passengers track the same train run | One fresh cache hit can serve both; no duplicate provider fetch while lease is held |
| Same train number on consecutive dates | Distinct run keys and stop observations |
| Stale provider response arrives after a newer one | Fenced/older write cannot overwrite new data |
| Two monitors claim one journey | Only current lease holder can commit |
| Passenger switches leg during monitoring | Old version cannot overwrite itinerary |
| GSI returns cancelled journey | Base-item condition prevents work |
| Initial assessment write crashes | Either state + alert intent both commit, or neither |
| Alert publisher crashes before publish | Lease expiry makes pending alert retryable |
| SNS times out after accepting publish | Retry may duplicate; logical alert identity remains stable |
| Retry identical POST | One journey/booking/option mutation; original response returned |
| Reuse key with different body | 409; no state change |
| Share expires but TTL hasn't removed row | Access denied |
| Incorrect OTP / simultaneous attempts | Version/attempt limits prevent unlimited guesses or double use |
| Quota at configured ceiling | Reservation denied before external request |
| Replay evaluates a high-risk connection | No SNS publish to real recipients or live record overwrite |
| A timetable/graph version changes | Future evaluations use new validated asset; past input references remain interpretable |

Local repository tests are necessary but not sufficient. Test transactions, GSI propagation, TTL application checks, permissions and crash-retry scenarios in an isolated AWS environment. Validate actual costs and performance before claiming production readiness.

## AWS reference documentation

- [Global secondary indexes](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/GSI.html)
- [TransactWriteItems API](https://docs.aws.amazon.com/amazondynamodb/latest/APIReference/API_TransactWriteItems.html)
- [Time to Live](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/TTL.html)
- [SNS Publish API](https://docs.aws.amazon.com/sns/latest/api/API_Publish.html)
- [DynamoDB service quotas](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/ServiceQuotas.html)
