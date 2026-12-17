# FogMode data staging

`raw/` contains local copies of the five user supplied files. These are ignored by Git because source ownership/redistribution rights have not been confirmed. `processed/` is also generated and ignored. Do not ship raw or derived assets to S3 until source rights, source version and validation are recorded.

| File | Appropriate use | Limits |
|---|---|---|
| `train_schedule_india.csv` | Ordered-stop lookup and offline schedule candidate generation | No dated operating calendar or current-running confirmation; midnight placeholders need review |
| `timetable_patterns_combined.csv` | Supplemental corridor/time pattern checks | Every sample row claims all seven days; not reliable operating-day authority |
| `12919.csv` | Single-train retrospective delay variability exploration | Not live status, no passenger transfer outcome labels, missing/unreported rows |
| `export.geojson` | Raw Kalyan OSM evidence for manual graph construction | Disconnected features; not a safe routable graph; OSM attribution/ODbL apply |
| `station_validation.csv` | Candidate station identity QA | Many records have blank codes or are not physically connected; not authoritative nationwide station lookup |

Run preprocessing from the repository root with `python data/scripts/preprocess.py`. Its output is an audit report and a conservative schedule index. It also computes descriptive reported-delay changes between successive stops for the one historical train; these are proxies, not a calibrated uncertainty distribution, and the report explicitly prohibits using total delay as extra live ETA delay. It deliberately does not create a calibrated missed-connection probability or infer walking links from the GeoJSON.

For real-time journeys, the live adapter should supply normalized, dated observations. Schedule rows are fallback candidates only and must be labelled `TIMETABLE`.
