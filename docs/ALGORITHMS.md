# How FogMode decides whether a connection can be saved

**Algorithm design · AWS Winter Hacks 2026**

FogMode answers three questions a conventional delay tracker cannot answer from train timetables alone:

1. **Will I realistically catch my second train?**
2. **When should I act, and what can I do to save my connection?**
3. **If I miss it, which service can I actually take next?**

> **Status:** Core provider-independent algorithms are implemented on `feat/decision-engine`; live provider wiring, empirical calibration and accuracy validation remain outstanding.

## Implemented module map

| Capability | Module | Current boundary |
|---|---|---|
| Interval risk assessment | `backend/risk_engine/assessment.py` | `assess_connection` consumes normalized station snapshots and returns the API_CONTRACT Pydantic assessment; stale/missing evidence returns UNKNOWN, cancellation/departure overrides buffer, and probability remains null without validation |
| Alert decision policy | `backend/risk_engine/alerts.py` | Pure decision helper; persistence, idempotency and SNS outbox belong in Member 1's adapters |
| Transfer estimate and deadlines | `backend/services/decisions.py` | Profile factors and base margins are provisional policy defaults, not measured station data |
| Dijkstra station route | `backend/navigation/dijkstra.py` | Accepts an already verified directed graph; raw OSM is never treated as a routable graph |
| Rescue ranking and dated Plan B | `backend/services/decisions.py`, `backend/services/planner.py` | Uses supplied schedule/live snapshots; no ticket or seat availability claim |
| CSV preprocessing and dated schedule search | `backend/railway/preprocessing.py`, `backend/railway/timetable_index.py`, `data/scripts/preprocess.py` | Preserves train IDs, quarantines malformed stop sequences, infers overnight origin dates, marks timetable/service days unverified, and emits ignored compressed index artifacts under `data/processed/` |
| KYN OSM graph conversion | `backend/navigation/station_graph.py` | Emits a partial candidate graph with all edges unverified; Dijkstra refuses to return a passenger route until edges are physically reviewed |

All modules are pure Python and have no AWS dependency. Member 1 can call these from Lambda handlers and persist input provenance, graph/data version, assessment, alert state and next evaluation time in DynamoDB. Member 3 can consume the resulting assessment and reason codes without reimplementing the logic. Numeric thresholds, profile factors and any future alert schedule must be configured and calibrated before passenger-facing operational use.

## A journey through FogMode

Consider a passenger changing trains at **Kalyan Junction (KYN)**.

| Incoming leg | Connecting leg |
|---|---|
| Scheduled arrival: 10:00 AM | Expected departure: 10:45 AM |
| Expected arrival: **10:33 AM** | Departure platform: 7 |
| Arrival platform: 2 | Passenger has luggage and is unfamiliar with the station |

The passenger originally had 45 minutes to change trains. Now there are only **12 minutes**. A normal transfer might take 16 minutes, while a guided route might take 11 minutes.

Can the connection still be saved? What if the first train loses another five minutes? That is the decision FogMode must make.

**All journey times, route weights, passenger observations and thresholds in this walkthrough are illustrative, not verified Kalyan train records or measured performance.**

![Seven algorithms working together](diagrams/algorithm-pipeline.png)

## 1. Which algorithms do we use?

| Question | Algorithm | Why this choice |
|---|---|---|
| Will I miss my connection? | Empirical Monte Carlo simulation + interval fallback | Accounts for timing uncertainty without requiring large-scale model training |
| When should I get an alert? | Finite state machine with hysteresis | Explainable transitions and no repetitive delay notifications |
| How long will the transfer take me? | Weighted duration estimation + robust calibration | Personalizes the estimate and improves it with credible feedback |
| When is it too late to act? | Backward deadline calculation | Produces an actionable time, not just a risk label |
| Which way should I walk? | Weighted Dijkstra | Finds the fastest permitted route through a small pedestrian graph |
| Can an intervention save the connection? | Constrained enumeration and ranking | Compares a few practical actions without an unnecessary general-purpose optimizer |
| Which train should I take next? | Time-dependent timetable search + risk-aware ranking | Finds actual dated services, not merely shortest geographical paths |

## 2. Connection risk — beyond a countdown

**Algorithm:** empirical Monte Carlo simulation with an interval-based fallback.

**Input:** arrival estimate, departure estimate, required transfer-time range, historical remaining-delay variability and source freshness.  
**Output:** buffer range, risk level, evidence quality and reasons; numerical probability only when validated.

The simplest calculation is:

```text
Available time = outbound departure − inbound arrival
Required time  = alighting + walking + finding coach + boarding allowance
Buffer         = available time − required time
```

For our passenger: **12 − 11 = +1 minute**. A single point estimate makes this look possible. But a one-minute buffer is fragile.

![Connection buffer under five illustrative arrival scenarios](diagrams/risk-scenarios.png)

In implementation, sample plausible joint arrival, departure and transfer scenarios. Count scenarios with a nonpositive buffer. A validated model can report that fraction as a risk estimate. The five scenarios above explain the mechanism; they are not evidence of an actual 40% miss probability.

### Handling the hard part: patchy information

| Information quality | Decision |
|---|---|
| Fresh observation | Use the newest normalized observation |
| Predicted timing | Model remaining timing uncertainty |
| Stale update | Retain last-known time, expose age and use supported wider bounds |
| Missing platform | Use a conservative transfer range or unknown |
| No defensible estimate | Return UNKNOWN, not a fabricated probability |

Historical total delay is not added to an already delayed live ETA. We need **remaining delay changes** or historical prediction errors. If the sample lacks prior ETA snapshots, delay increments are only a proxy. Shared disruption can affect both trains, so use paired observations or conservative joint scenarios instead of assuming independence.

For MVP, a conservative buffer interval is enough: use early outbound departure, late inbound arrival and high transfer time for the lower bound; reverse the bounds for the upper estimate. When the interval crosses zero, the connection is uncertain.

## 3. Intelligent alert timing — notify only when it matters

**Algorithm:** deadline-aware finite state machine (FSM), hysteresis and idempotent notification policy.

**Input:** fresh risk assessment, previous state/alert, action deadline and significant changes.  
**Output:** send, suppress or escalate; reason, state and alert identity.

FogMode does not alert simply because a train is late. It notifies when a passenger has something meaningful to do.

| Previous → new state | Example in our journey | Notification |
|---|---|---|
| Normal → Caution | Available time drops while approaching KYN | Early heads-up |
| Caution → Caution | Same risk arrives in another poll | Suppress duplicate |
| Caution → High risk | Guided transfer becomes marginal | Prepare for arrival and review help |
| High risk → Likely infeasible | No safe transfer remains | Suggest Plan B |
| High risk → Normal | Outbound departure shifts later | Meaningful recovery update |
| Any → Unknown | Important data becomes unreliable | Explain uncertainty if material |

**Hysteresis** uses different escalation and recovery thresholds so risk does not flicker. **Deadline rules** allow a timely alert even if the state stays unchanged. **Deduplication** tracks the logical alert episode, not every monitoring tick.

Example policy defaults for a calibrated probability model only: enter caution at 25%, recover below 15%; enter high risk at 60%, recover below 45%. These are provisional settings, not official or validated thresholds. Qualitative interval classifications work without a numeric model.

AWS path: EventBridge → Monitor Lambda → risk/alert policy → conditional DynamoDB claim → SNS → recorded publish outcome. Retries can still cause duplicate delivery after an ambiguous publish response; no exactly-once claim.

## 4. Personalized transfer duration — estimate the passenger, not just the station

**Algorithm:** additive weighted time model; median residual correction with empirical error ranges after sufficient feedback.

**Input:** verified route length and traversal mode, profile, luggage, waiting/boarding allowances and credible station conditions.  
**Output:** duration estimate, conservative range and component breakdown.

| Guided route component | Illustrative time |
|---|---:|
| Alight safely | 1 min |
| Walk and traverse permitted station paths | 7 min |
| Locate coach on connecting platform | 1 min |
| Boarding margin | 2 min |
| **Total** | **11 min** |

Edge travel time = distance / profile-specific speed + mode/wait allowance. The model includes applicable luggage/crowding effects once rather than counting them in multiple penalties.

Once enough credible reports exist, compare actual and estimated transfer durations. Apply a median residual correction, shrunk toward zero when observations are sparse. Show sample counts and error ranges. If exact coach position is unavailable, guide to verified platform access instead.

This is more realistic than a universal five-minute transfer assumption, while avoiding a learned model trained on fabricated passenger data.

## 5. Last safe decision — calculate backward

**Algorithm:** backward deadline calculation.

**Input:** departure/arrival timing bounds, transfer range and intervention lead time.  
**Output:** latest feasible arrival, action-specific deadline and remaining time to act.

![Last safe decision timeline with distinct transfer and porter deadlines](diagrams/decision-deadlines.png)

- Latest feasible arrival = departure − required transfer.
- Conservative latest arrival = early possible departure − high transfer estimate.
- If assistance must be present before alighting, its request deadline = earliest possible arrival − upper setup time.

A porter request deadline is different from a latest train arrival. If service or setup time is unknown, the deadline is unknown. A passed deadline removes an intervention or triggers re-confirmation; it never justifies unsafe rushing.

## 6. Station navigation — fastest suitable route

**Algorithm:** Dijkstra on a directed graph with nonnegative travel-time weights.

**Input:** station pedestrian graph, verified start and destination access points, mobility profile, current closures.  
**Output:** permitted route, distance, time and landmark-based instructions, or NO_ROUTE.

![Weighted station routing with accessibility constraints](diagrams/station-routing.png)

Dijkstra minimizes the sum of edge travel times. Filter inaccessible stairs and closed pathways before searching, not after. A longer lift-based path can be the correct route when stairs are unsuitable. If a lift is not verified operational, do not promise that route.

**Why Dijkstra instead of A*?** Our first station graph is small; we do not yet need a trustworthy geographical heuristic for dynamic passenger-specific weights.

Kalyan's inspected OSM extract contains five platform polygons and 31 pedestrian line features. It contains disconnected components, and lifts and exact coach stopping locations are not established. Build a level-aware graph only from verified connections; crossing geometry is not a pedestrian junction. Voice cues derive from mapped landmarks and passenger-confirmed location, not invented indoor GPS.

## 7. Connection rescue — compare actions, don't just display danger

**Algorithm:** constrained enumeration followed by ranking.

**Input:** baseline risk, transfer range for each possible action, accessibility, setup deadline and confirmed service availability.  
**Output:** recommended feasible intervention, rationale and alternative options.

For our example:

| Action | Estimated required time | Point buffer | Decision |
|---|---:|---:|---|
| Unguided transfer | 16 min | −4 min | Reject on point estimate |
| Guided navigation | 11 min | +1 min | Evaluate uncertainty; marginal |
| Guided + porter | 9 min | +3 min | Only evaluate if assistance confirmed in time |
| Next service at 11:20 (example) | 11 min | +36 min | Evaluate as Plan B |

A positive point buffer is not proof of feasibility. First reject unsafe, inaccessible, unavailable and expired interventions. Then compare conservative buffer and comparable validated risk for remaining actions. Prefer preserving the original connection only when sufficiently feasible; otherwise recover.

The algorithm searches just a few discrete actions, so enumeration is simple and testable. Real porter integration is unconfirmed; simulate booking only in explicitly labeled prototype mode.

## 8. Smart journey search and Plan B — use actual services

**Algorithm:** time-dependent timetable join + risk-aware ranking.

**Input:** origin/destination, journey date, dated train schedules, eligible hubs, transfer requirements and available live observations.  
**Output:** ranked two-leg itineraries or next achievable services, with eligibility and ticket-status caveats.

A route A → B → C is useful only if Train 2 leaves after the passenger can realistically reach it. Search departures by station and date using a sorted index. Join inbound arrival to onward departures by feasible time, then rank candidates by reliability and arrival at destination.

For Plan B, use the projected arrival at the interchange plus each candidate's own transfer requirement. Exclude known cancelled or departed trains. Refresh promising candidates when quota permits. Ask for confirmation before replacing the journey. A timetable result is not evidence of a valid ticket or confirmed seat.

## 9. Implementation notes for developers

The following compact contracts define the handoff between algorithms. Domain code should be pure Python where practical; AWS handlers manage persistence, scheduling and notifications.

| Function | Contract | Complexity |
|---|---|---|
| assess_risk | Snapshots + transfer range → risk/buffer/reasons | O(N) sampling; O(N log N) sorted quantiles |
| evaluate_alert | Assessment + prior + clock → notification decision | O(1) policy, excluding service calls |
| estimate_transfer | Route + profile + feedback → duration range | O(L) route edges |
| action_deadlines | Timing + actions → deadlines | O(K) actions |
| shortest_route | Graph + profile + endpoints → permitted route | O((V+E) log V) with heap; lazy duplicate entries O(E log E) |
| rescue | Journey + bounded actions → ranked feasible actions | O(K × C_r + K log K) |
| plan_journey | Dated timetable index + query → ranked connections | O(I log D + C × C_r + C log C), excluding index build |

N = scenarios; L = route segments; V/E = graph nodes/edges; K = actions; D = indexed departures; I = eligible inbound/interchange pairs; C = enumerated pairs; C_r = cost of risk assessment. Build departure index in O(D log D). External API latency is separate.

```python
# Design-level pseudocode: one pipeline shared by API and scheduled Lambda.
def evaluate_journey(journey, train_snapshots, station_graph, history, now):
    route = shortest_route_or_unknown(station_graph, journey)
    transfer = estimate_transfer(route, journey.profile)
    assessment = assess_risk(train_snapshots, transfer, history)
    deadlines = action_deadlines(train_snapshots, transfer)
    rescue = rank_feasible_actions(journey, assessment, deadlines)
    alert = evaluate_alert(assessment, rescue, deadlines, journey.previous_state, now)
    return assessment, rescue, alert
```

Implementation invariants: train-run key includes origin start date, train number remains a string, station event includes stop sequence when needed. Use dated UTC instants and IST display. Preserve observed/expected/scheduled separately; reject older snapshots. Keep LIVE/CACHED/REPLAY modes visible. Alert claims use conditional writes and record pending/published/failed outcomes. Do not expose API keys or unnecessary passenger data.

## 10. How we will prove the design

| Test scenario | Expected behavior |
|---|---|
| Both trains delayed | Recompute both legs, not only inbound |
| Stale prediction and missing platform | Wider supported uncertainty or UNKNOWN |
| Overnight train | Correct dated timestamp and operating day |
| Stairs inaccessible / lift failed | Valid alternative or NO_ROUTE |
| Platform changes during transfer | Re-route and reassess if graph is verified |
| Alert oscillates near threshold | Hysteresis suppresses repetitive warnings |
| Same event retried | Duplicate claim rejected |
| Porter unavailable or deadline passed | Do not recommend that intervention as feasible |
| Missed connection | Next feasible dated service; ticket status separate |
| Quota exhausted | Serve last-known information marked stale |

Evaluate historical patterns on held-out dates; do not leak future observations into model features. Compare risk intervals and actual train delay changes, and measure risk calibration (e.g., Brier score) only if real outcome labels exist. Separate modeled passenger transfer outcomes from observed train data. Verify walking estimates with safe, timed route samples; measure median absolute error. Report warning lead time, false alerts, and duplicate-alert behavior. No benchmark is claimed until testing is complete.

**Delivery order:** deterministic buffer + interval fallback + FSM + Plan B first; then validated navigation and transfer estimation, empirical scenarios, rescue and planner. This preserves the core problem statement if advanced features need to be deferred.

---

**The engineering goal:** a timely, explainable decision that helps a passenger act safely — even when the available railway information is incomplete.
