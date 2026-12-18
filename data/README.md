# FogMode data staging

`raw/` contains local copies of the five user supplied files. These are ignored by Git because source ownership/redistribution rights have not been confirmed. `processed/` is also generated and ignored. Do not ship raw or derived assets to S3 until source rights, source version and validation are recorded.

| File | Appropriate use | Limits |
|---|---|---|
| `train_schedule_india.csv` | Ordered-stop lookup and offline schedule candidate generation | No dated operating calendar or current-running confirmation; midnight placeholders need review |
| `timetable_patterns_combined.csv` | Supplemental corridor/time pattern checks | Every sample row claims all seven days; not reliable operating-day authority |
| `12919.csv` | Single-train retrospective delay variability exploration | Not live status, no passenger transfer outcome labels, missing/unreported rows |
| `export.geojson` | Raw Kalyan OSM evidence for manual graph construction | Disconnected features; not a safe routable graph; OSM attribution/ODbL apply |
| `station_validation.csv` | Candidate station identity QA | Many records have blank codes or are not physically connected; not authoritative nationwide station lookup |

Run preprocessing from the repository root with `python data/scripts/preprocess.py`. Its output is an audit report, compressed ordered-stop index (`schedule_stops.jsonl.gz`), and candidate KYN graph (`station_KYN_graph.json`). It also computes descriptive reported-delay changes between successive stops for the one historical train; exact duplicates and ambiguous stop keys are excluded from these summaries. The values are proxies, not calibrated uncertainty distributions, and the report prohibits adding historical total delay to a live ETA. No calibrated missed-connection probability is produced.

The KYN graph output is deliberately `UNVERIFIED`: OSM geometry is converted into candidate edges, but platforms are not connected to paths without evidence and no edge is enabled for routing until reviewed. Dijkstra can load the graph format, but currently returns no passenger route from this asset. Physical station validation is still required.

For real-time journeys, the live adapter should supply normalized, dated observations. Schedule rows are fallback candidates only and must be labelled `TIMETABLE`.
