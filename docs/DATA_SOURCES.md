# FogMode — Data Sources & Evidence

**Data inventory and integration specification | 18 December 2026**

FogMode needs four different kinds of evidence: when trains will arrive/depart, how uncertain those estimates are, how a passenger can transfer through the station, and which onward train is realistically available. No single source supplies all four.

This document describes the actual samples inspected, the provider interfaces checked, and the conditions under which FogMode can use their data. It does **not** claim that every source is already integrated or that a prediction model has been validated.

Related: [Architecture](ARCHITECTURE.md) · [Algorithms](ALGORITHMS.md) · [API contract](API_CONTRACT.md) · [Database schema](DATABASE_SCHEMA.md)

## 1. Data at a glance

| Data source | What it supplies | What FogMode uses it for | Current evidence |
|---|---|---|---|
| [RailRadar API](https://railradar.in/docs) | Dated train status, estimated timings, platform, coach formation, timetable search | Connection risk, platform changes, Plan B | Three endpoints successfully tested by the team |
| [Indian Railways Runs — Hugging Face](https://huggingface.co/datasets/yadavsaurabh/indian-railways-runs) | Historical stop-level train running and delays | Estimate historical timing variability | One train CSV inspected |
| Team timetable CSV | Ordered stops, scheduled arrival/departure, station identifiers | Offline timetable index and test candidates | File inspected; schedule validity unverified |
| [OpenStreetMap](https://www.openstreetmap.org/copyright) via [Overpass Turbo](https://overpass-turbo.eu/) | Platform geometry, pedestrian paths, steps and bridges | Station routing and walking-time estimation | KYN extract inspected; routes need validation |
| Passenger input | Two train legs, coach, luggage, mobility and familiarity | Personalized transfer estimate | Proposed user input |
| Passenger feedback | Measured transfers and station conditions | Improve estimates and route selection | No collected/validated feedback yet |
| Porter provider | Availability, pickup, assignment, setup time | Assistance recommendation | No real provider integration; labelled prototype only |

```text
 RailRadar ───────► Normalized snapshots ───► DynamoDB train cache
 Historical CSV ──► Cleaned delay profiles ┐
 Team timetable ──► Dated search index     ├─► Versioned S3 assets
 OSM extract ─────► Verified station graph ┘
 Passenger input ─► Journey profile ─────────► DynamoDB journeys
 Feedback ────────► Review + calibration ────► Activity records

                    All usable evidence
                            │
                Connection decision engine
                            │
             Risk · Alerts · Routes · Plan B
```

## 2. Live railway data — RailRadar

Base URL: `https://api.railradar.in`  
Authentication: Bearer API key, held only by the backend adapter.  
Provider: independent third-party service, not an official Indian Railways/CRIS/IRCTC feed. Its [documentation](https://railradar.in/docs) describes a combination of onboard user GPS, route matching and compiled railway data; coverage and precision vary.

### Endpoints

| Endpoint | Role | Team evidence |
|---|---|---|
| [GET /v1/trains/{number}/live](https://railradar.in/docs/live-train-status) | Obtain a current dated run, route-stop timings, platform and tracking metadata | Train 12919, start date 17 Dec 2026; successful response after initial authentication error |
| [GET /v1/trains/between/{from}/{to}](https://railradar.in/docs/trains-between-stations) | Search dated direct services for each leg/alternative | NDLS → CNB, 18 Dec 2026; 29 scheduled services reported in prior test |
| [GET /v1/trains/{number}/coaches/{station}](https://railradar.in/docs/station-coach-position) | Obtain relative coach order, station/platform context | 12919 at NDLS; successful station-specific formation response |
| GET /v1/trains/{number} | Static schedule and train identity | Documented; not tested by team |
| [GET /v1/stations/{code}/live](https://railradar.in/docs/station-live-board) | Optional station departure/arrival board, potential shared refresh optimization | Documented; not tested by team |

All three team-tested requests are recorded in prior terminal logs. A successful response is proof of access and payload shape, not proof of accuracy, uptime or complete railway coverage.

### Normalize once, use everywhere

The decision engine must never depend on vendor-specific field names.

| Provider field or concept | Internal contract | Rule |
|---|---|---|
| trainNumber / startDate | train_number / origin_start_date | Preserve train number as string; startDate is the run's origin date |
| route stationCode / sequence | station_code / stop_sequence | Resolve the correct stop, including repeated station visits |
| scheduledArrival / scheduledDeparture | scheduled_arrival / scheduled_departure | Dated UTC timestamp, not only HH:mm |
| expectedArrival / expectedDeparture | expected_arrival / expected_departure | Map when supplied; if missing, derive only from a valid dated schedule and explicit applicable delay |
| actualArrival / actualDeparture | actual_arrival / actual_departure | Require evidence of the actual event; never copy an ETA |
| platform | platform | Nullable string; not a guaranteed allocation |
| provenance / status / trackingMode | timing_provenance, platform_provenance, status | Map per field where defensible; missing platform provenance becomes UNKNOWN |
| lastUpdatedAt / stop-specific update time | source_updated_at | Use only relevant provider observation time; keep per-field times if available |
| Backend receipt clock | fetched_at | Receipt time, not renewed source freshness |

The live endpoint is called by train number; verify the returned startDate matches the requested run. Never attach a different day's status to a journey. Dated between-stations search filters the date at the boarding station, which can differ from the origin date. Resolve the run identity before monitoring. Coach formation may also be undated; reject mismatches or present only as a relative hint.

A missing delay is not a zero-minute delay. A response timestamp alone does not establish a particular stop's observation time. A train-level current delay is not automatically the delay at the interchange.

### Quota and failure handling

The team account showed **500 requests per billing period and 30 requests/minute**. The provider's [dedicated rate-limit documentation](https://railradar.in/docs/rate-limits) lists those same limits; its quickstart contains a different illustrative quota, so use dashboard/response headers as authoritative. Every valid-key attempt can consume quota, including failures. Billing reset is not necessarily the first of a calendar month.

| Situation | Adapter behaviour |
|---|---|
| Multiple passengers monitor the same dated train | Share one cached snapshot/refresh lease |
| Train is far from interchange | Evaluate from cached evidence; request refresh only if justified |
| Connection becomes time-sensitive | Prioritize a quota-permitted refresh |
| 401 or 403 | Stop requests; fix credentials/configuration |
| Timeout / 5xx | Bounded backoff; reserve quota before any retry |
| 429 or exhausted period | Defer refresh, expose stale evidence; stop when budget exhausted |
| Missing date, timing or platform | Reject mismatched run; return supported fallback or explicit unknown |
| Provider result is older | Preserve newer authoritative observations |

Budget example: two independent requests per refresh pair, every two minutes for a two-hour journey, would consume 120 requests (24% of the 500-request budget), excluding initial fetches, search or retries. Continuous unrestricted live monitoring is therefore not viable on the free plan.

Reserve a configurable demo budget, share the quota ledger across Lambdas, and never rotate accounts or scrape the provider to bypass limits. The dashboard reads DynamoDB, not the vendor on each poll. Keep raw payloads only if permitted by [provider terms](https://railradar.in/terms); do not commit credentials, unredacted terminal logs or unrestricted cached provider dumps.

## 3. Historical railway data — how uncertainty is estimated

Dataset: [yadavsaurabh/indian-railways-runs](https://huggingface.co/datasets/yadavsaurabh/indian-railways-runs).  
Local sample: `12919.csv` (Malwa Express train number).  
Dataset card declares GPL-3.0; original upstream provenance and rights for our use/redistribution must still be checked. Do not infer that public download access grants unrestricted redistribution.

### Measured local sample audit

Counts below are from the supplied CSV, including raw duplicates. They are not counts for the complete Hugging Face dataset.

| Measurement | Result |
|---|---:|
| Raw stop rows | 87,986 |
| Date field range | 2020-01-01 – 2026-08-31 |
| Distinct date values | 1,751 |
| Distinct station codes | 73 |
| Exact duplicate rows beyond first | 350 |
| Extra rows sharing date/train/station/sequence key | 352 |
| Unreported rows (reported=0) | 9,204 |
| Missing arrival delay | 15,246 |
| Missing departure delay | 12,726 |
| Missing sequence | 1,758 |
| Missing platform | 2,428 |

The dataset contains scheduled/actual timing, delay, stop sequence, platform, report status and report time. Multiple train timetable variants may coexist in history. A date field is not assumed to have the same meaning as the provider's origin start date until validated.

### Processing pipeline

1. Preserve raw CSV privately and its content hash. Parse identifiers as strings and dates explicitly.
2. Validate run-date semantics, stop sequence, station changes and overnight timestamps. Quarantine unresolved or conflicting records; do not deduplicate missing sequence blindly.
3. Remove exact duplicates; resolve remaining duplicates with defensible observation evidence. Exclude unreported or missing values for the measurement being estimated; never replace them with zero delay.
4. Compute remaining delay changes between an upstream reported stop and the interchange, or prediction errors if historical ETA snapshots exist. Align by run and station. This is a proxy when actual live ETA history is absent.
5. Estimate empirical delay quantiles by train, station pair, lead time and sufficiently supported seasonal buckets. Retain sample counts and sparse-data fallback rules. Split train/validation data by date/run so one run cannot leak between splits.
6. Write versioned compact statistics to S3 with data quality report and coverage metadata. Keep joint inbound/outbound disruption assumptions explicit.

**Why not train a model immediately?** This file describes one train's stop-level history. It does not provide labelled passenger missed connections, measured station transfers or necessarily matched outbound runs. It cannot support a calibrated missed-connection probability by itself. Implement an interval-based risk engine first; use empirical simulation only when the required evidence and held-out validation support it. No model accuracy claim has been made.

## 4. Timetable data and teammate datasets

All counts below are raw data rows excluding headers. These files were supplied by a teammate; original sources, collection dates and redistribution rights have not been established.

| File | Rows | Decision |
|---|---:|---|
| train_schedule_india.csv | 186,124 | Primary candidate for offline ordered-stop index after validation |
| timetable_patterns_combined.csv | 208,660 | Supplemental corridor/time checks only; not operating-day authority |
| corridors_maharashtra_with_locals.csv | 2,597 | Optional regional topology reference; not live schedule or walking graph |
| corridors_maharashtra_with_locals (1).csv | 2,597 | Byte-identical duplicate; exclude |
| station_validation.csv | 819 | Candidate station mapping/QA reference; verify codes |
| railway_edges.csv | 854 | Rail network edges, unsuitable for passenger navigation |
| corridor_mapping_qa_repaired.csv | 371 | Topology QA evidence, not a schedule or station map |
| asset_maintenance_history_v3.csv | 500 | Out of scope; asset failure labels are not train delay or connection evidence |
| western_line_qa.txt, maharashtra_coverage_check.txt | — | QA notes only; not production feeds |

The schedule file contains 11,113 distinct train-number strings, 8,151 distinct station-code strings and 828 KYN stop rows. Its train/sequence keys are unique **in the supplied file**, which does not prove dated current service validity. Every row in the pattern file has the same `days_of_week=1234567`, so it cannot independently establish that trains really operate daily.

### Offline search index

- Keep train numbers as strings. Some source identifiers have lost leading zeros; resolve against a trusted canonical train identifier rather than padding indiscriminately.
- Group by train and ordered stop sequence; distinguish passes and valid boarding stops when evidence permits.
- Interpret midnight time fields carefully: a source/destination placeholder such as 00:00 is not automatically a real arrival. Resolve service-day offsets before timestamp conversion. If unresolved, do not produce a confirmed itinerary.
- Resolve current schedules and operating days from the dated provider search where available. Build a station departure index and join feasible inbound/outbound legs at an eligible interchange; use each route's transfer requirement.
- The decision-engine preprocessing command writes a compressed ordered-stop candidate index. Non-numeric stop sequences are quarantined; requested boarding date is converted to train `origin_start_date` using inferred overnight offsets. The result remains timetable-only and does not validate service days.
- Label timetable-only candidates as scheduled/unverified, not running or ticket-confirmed. Offline fallback may provide no verified candidate rather than invent one.

Railway edges connect railway infrastructure, not safe walkable passenger paths. They must never be converted into platform-crossing instructions.

## 5. Station navigation — initial coverage Kalyan Junction (KYN)

Source: OpenStreetMap data extracted via Overpass Turbo. Local file: `export.geojson`. Export metadata timestamp: 17 Dec 2026, 17:21:19 UTC.

| Feature | Measured count |
|---|---:|
| Platform polygons | 5 |
| Pedestrian lines | 31 |
| Footways / steps / paths | 15 / 14 / 2 |
| Lines tagged bridge=yes | 13 |
| Railway station point | 1 |
| Pedestrian exact-coordinate connected components | 5 |
| Distinct pedestrian coordinate vertices | 83 |
| Lines with level or wheelchair tag | 0 |

Platform polygons have reference labels including paired references such as 2;3 and 6;7. Their presence does not establish accessible entrances or correct physical coach stopping points. Exact-coordinate components have sizes 67, 5, 5, 3 and 3; this is a basic geometry check, not a complete topological/level-aware graph.

### Reproduce the extract

Open [Overpass Turbo](https://overpass-turbo.eu/), run the following query and export GeoJSON. It retrieves candidates around KYN; filter to the actual station boundary and validate before routing.

```overpass
[out:json][timeout:60];
(
  nwr["railway"="platform"](around:700,19.23582,73.13081);
  nwr["public_transport"="platform"](around:700,19.23582,73.13081);
  way["highway"~"^(footway|steps|path|pedestrian|corridor)$"](around:700,19.23582,73.13081);
  nwr["highway"="elevator"](around:700,19.23582,73.13081);
  nwr["entrance"](around:700,19.23582,73.13081);
  nwr["railway"="station"](around:700,19.23582,73.13081);
);
out geom;
```

Raw map → station-specific graph → verify walkable connections/levels → compute route weights → versioned S3 graph. Use OSM object identities and validated connections; don't join intersecting geometries automatically, especially across different levels. Add missing links only after verification. No verified elevator exists in this extract; do not promise a wheelchair route without evidence. Route to a verified platform access point if coach stopping coordinates are unknown. If no route is verified, expose NO_ROUTE / UNKNOWN and show station instructions where available.

The current preprocessing output is a **candidate graph**, not a verified graph: OSM line geometry is converted into directed segment edges, but all edge `verified` flags remain false, no platform-to-path connectors are inferred, and Dijkstra returns no passenger route until a reviewer validates edges and station access. The generated asset preserves OSM attribution, level/layer tags, unknown accessibility, and provisional walking-speed weights. Physical station inspection or trusted station plans are required before changing verification status.

Coach sequence alone does not reveal physical stopping coordinates. Browser GPS is not reliable indoor positioning; voice guidance should follow the verified path using manual landmark/checkpoint confirmation until real positioning is validated.

Attribution: **© OpenStreetMap contributors** with a link to [copyright and ODbL](https://www.openstreetmap.org/copyright). Retain data-source attribution in map and graph manifests; comply with applicable ODbL obligations when distributing derived databases. OSM tile services have separate usage policies; offline maps should cache only authorized assets, not bulk-download public tiles.

## 6. Passenger data and assistance

| Input | Purpose | Validation / privacy |
|---|---|---|
| Dated legs + station | Journey identity | Validate both stops and run dates |
| Coach, party size, luggage, mobility, familiarity | Transfer duration personalization | Optional coach, no medical details |
| Actual timed transfer | Calibration residual | Linked to graph/route version; reject impossible durations and review outliers |
| Temporary closure/congestion report | Station-condition evidence | Timestamp, linked graph edge, review before routing changes |
| Porter availability/lead time | Evaluate whether assistance can save connection | No real provider yet. No confirmed availability in live mode without integration |
| Family sharing | Read-only journey status | Consent, expiring secret, no unnecessary passenger details |

Voice instructions, notifications and family sharing are derived from these data; they do not require separate external datasets. A prototype OTP confirms a simulated booking workflow, not actual porter availability.

## 7. Freshness and source precedence

| Evidence | Use |
|---|---|
| Fresh relevant observation | Anchor assessment, retain field-level provenance |
| Predicted timestamp | Estimate with explicit uncertainty |
| Valid cached observation | Preserve original timestamp and widen supported uncertainty; show age |
| Timetable-only | Scheduled estimate; not confirmation of live running |
| Missing, conflicting or indefensible data | UNKNOWN, no fake precision |
| Historical statistics | Prior/variability evidence only, not current status |

Define data age from source_updated_at when available, not last API fetch. Initial configurable policy: use stricter freshness near interchange than far away; exact cutoffs are policy defaults to be validated, not guaranteed provider SLAs. If source-specific age/provenance is unknown, use UNKNOWN rather than fresh.

Three product modes: **LIVE** (provider evidence can still be predicted or stale), **CACHED** (last-known/timetable fallback), **REPLAY** (clearly labelled historical or synthetic scenario). Replay uses separate train keys and never publishes real notifications or books a real porter. Poor phone network caches the last legitimate dashboard and authorized route in IndexedDB; AWS can still evaluate independently.

## 8. Reproducibility and repository policy

```text
data/
  schedules/         # permitted normalized timetable samples
  stations/          # graph assets + manifests + OSM attribution
  scenarios/         # original synthetic test fixtures
docs/
  DATA_SOURCES.md
```

Keep raw downloads out of Git until rights are verified. Store permitted assets privately in S3 using the versioned prefixes in DATABASE_SCHEMA.md. Publish cleaning scripts, small approved fixtures and source manifests; no API keys or raw terminal logs. Each versioned manifest records source URL, collection time (or unknown), input SHA-256, terms/license, transform version, output hash, row counts, coverage and validation status.

Input fingerprints from the inspected local files (SHA-256):

```text
12919.csv                         ee69e83376bf3ca81b65c58d03b3e575488505d986150e2525cfc40e22e2268d
train_schedule_india.csv          ca6b9a677212601e303f8ba8ea3f7639133a9ffa7f6208649cbae3140de84235
timetable_patterns_combined.csv   10710143c923e58471aa58985eb61fdc6e969ea87cb4bca2dbae22f31bd513a7
export.geojson                    78ef7558d12578f10df2bd0af55b455be264f2c242bb9fb895f5ceb5310f95b9
```

Fingerprints identify inspected bytes, not a guarantee of origin or accuracy.

## 9. Integration gates

| Before enabling… | Verify… |
|---|---|
| Live journey tracking | Returned run date matches; both interchange stops can be identified; timestamp provenance retained |
| Automated Plan B | Candidate runs on the boarding date; actual transfer requirement applied; cancelled/departed services excluded when known |
| Probability display | Representative joint or conservative scenario evidence; held-out calibration with real outcome labels; otherwise null |
| Station routing | Graph connected via verified pedestrian links; accessibility restrictions; no unsupported coach coordinates |
| Feedback-based adjustment | Sufficient reviewed actual transfer measurements; versioned calibration; report error on held-out samples |
| Real porter assistance | Actual provider participation, verified availability, setup time and secure OTP delivery |
| Public redistribution | Rights/attribution for each provider, dataset and graph artifact |
| Hackathon demo | Recorded/replay scenarios plus optional quota-controlled live test; every mode identified honestly |

This design keeps the core challenge independent of unavailable indoor GPS, porter integration or large-scale model training: FogMode can already be implemented around two dated train legs, transparent transfer-time ranges, decision deadlines and credible alternative services.

### Source references

- [RailRadar documentation](https://railradar.in/docs) · [Live endpoint](https://railradar.in/docs/live-train-status) · [Between-stations search](https://railradar.in/docs/trains-between-stations) · [Station coach alignment](https://railradar.in/docs/station-coach-position) · [Quota policy](https://railradar.in/docs/rate-limits) · [Terms](https://railradar.in/terms)
- [Indian Railways Runs dataset card and files](https://huggingface.co/datasets/yadavsaurabh/indian-railways-runs)
- [OSM copyright and license](https://www.openstreetmap.org/copyright) · [Overpass GeoJSON export format](https://wiki.openstreetmap.org/wiki/Overpass_turbo/GeoJSON)
- Team-provided CSVs and sanitized terminal-test observations described above; original CSV publishers remain unverified.
