<p align="center">
  <img src="docs/diagrams/readme-hero.svg" alt="FogMode — Know before you miss your connection. Indian Railways · Team Mirai Devs · AWS Winter Hacks 2026" width="100%">
</p>

<p align="center">
  <a href="https://fogmode-onx1rb.amplify.app/"><strong>Open the live app</strong></a> &nbsp;·&nbsp;
  <a href="https://youtu.be/vgPbdOJRe8Q"><strong>Watch the demo</strong></a> &nbsp;·&nbsp;
  <a href="#product-walkthrough">Product walkthrough</a> ·
  <a href="#system-architecture">System architecture</a>
</p>

> FogMode plans and monitors two-leg journeys, estimates whether a passenger can make a transfer, and helps them recover when a connection becomes risky. The verified demonstration uses clearly labelled replay data; live railway monitoring is disabled by default.

<details>
<summary><strong>Contents</strong></summary>

- [Problem and audience](#the-problem)
- [Solution and project summary](#our-solution)
- [Product walkthrough](#product-walkthrough)
- [Product workflow](#product-workflow)
- [AWS architecture](#system-architecture)
- [AWS open-source tools and services](#aws-integration)
- [Engineering highlights](#engineering-highlights)
- [Tech stack](#tech-stack)
- [Challenges and learnings](#challenges-and-learnings)
- [Testing and limitations](#testing-and-limitations)
- [Installation and setup](#installation-and-setup)
- [Future scope](#future-scope)
- [Team](#team)

</details>

## The problem

When an inbound train is delayed, a timetable alone cannot tell a passenger whether there is enough time to change platforms and board the next train. Transfer windows shrink while passengers have different mobility, luggage, familiarity, and assistance needs. Many delay tools report train status but leave passengers to work out the connection risk and their next move themselves.

**Who it is for:** passengers planning or taking a two-leg Indian Railways journey, especially those changing at an unfamiliar station or who need more time because of mobility, luggage, or group travel. FogMode also offers read-only journey sharing so a trusted person can follow connection progress.

## Our solution

FogMode combines dated train evidence with a passenger-aware transfer estimate. It reports a risk band with reasons and data freshness, surfaces station-route guidance and assistance options, and finds a dated Plan B when the original connection is no longer feasible. Missing or stale evidence stays visible as uncertainty; the app does not manufacture a miss probability.

### Project summary

FogMode is a passenger-facing connection-protection PWA for two-leg Indian Railways journeys. It helps a traveller plan a transfer, understand how delay and transfer time affect their connection, follow a journey, and review recovery options. Timetable candidates are not ticket confirmations, the KYN route is illustrative, and porter assistance is simulated.

### AWS in the project

AWS hosts the web experience and runs the backend journey and monitoring workflows. The browser calls an API Gateway HTTP API backed by Lambda. A scheduled Lambda worker checks due journeys even when a passenger closes the app. DynamoDB stores journey state and shared train snapshots; optional SNS alerts are sent only when enabled. The live RailRadar provider path is quota-guarded and disabled by default.

## Product walkthrough

The deployed app includes a 3D train hero, connection planning, passenger preferences, journey monitoring, replay scenarios, station routing, simulated porter assistance, recovery options, shared journey access, and an offline last-known view.

<table>
  <thead>
    <tr><th align="center">Product screen</th><th align="center">Product screen</th></tr>
  </thead>
  <tbody>
    <tr>
      <td align="center" valign="top" width="50%"><strong>Home hero</strong><br><img src="docs/screenshots/home-hero.png" width="220" alt="FogMode home page with 3D train visualization"><br><sub>3D train hero and journey entry points.</sub></td>
      <td align="center" valign="top" width="50%"><strong>Home capability cards</strong><br><img src="docs/screenshots/home-feature-cards.png" width="220" alt="FogMode cards for connection risk, station navigation, and Plan B"><br><sub>Risk prediction, station exploration, and recovery.</sub></td>
    </tr>
    <tr>
      <td align="center" valign="top"><strong>Journey search</strong><br><img src="docs/screenshots/journey-search.png" width="220" alt="Journey search with supported station suggestions and travel date"><br><sub>Search supported stations and choose a travel date.</sub></td>
      <td align="center" valign="top"><strong>Navigation menu</strong><br><img src="docs/screenshots/navigation-menu.png" width="220" alt="FogMode navigation menu showing journey and recovery sections"><br><sub>Main product areas from the mobile navigation.</sub></td>
    </tr>
    <tr>
      <td align="center" valign="top"><strong>Active journey timeline</strong><br><img src="docs/screenshots/active-journey-timeline.png" width="220" alt="Active journey timeline with inbound and connecting train details"><br><sub>Two train legs, interchange, transfer estimate, and deadline.</sub></td>
      <td align="center" valign="top"><strong>Active journey support</strong><br><img src="docs/screenshots/active-journey-assistance.png" width="220" alt="Connection protection status, assistance options, and notification history"><br><sub>Monitoring status, assistance entry points, and updates.</sub></td>
    </tr>
    <tr>
      <td align="center" valign="top"><strong>Connection risk</strong><br><img src="docs/screenshots/connection-risk-caution.png" width="220" alt="Caution assessment showing limited timetable information, transfer range, and estimated spare time"><br><sub>Caution with timetable-only evidence; live operation and platforms are unconfirmed.</sub></td>
      <td align="center" valign="top"><strong>My Journeys</strong><br><img src="docs/screenshots/my-journeys.png" width="220" alt="My Journeys list with active journey, risk, and transfer buffer"><br><sub>Journey status, connection risk, and transfer buffer.</sub></td>
    </tr>
    <tr>
      <td align="center" valign="top"><strong>Station navigation</strong><br><img src="docs/screenshots/station-navigation.png" width="220" alt="Illustrative 3D KYN station route with step guidance"><br><sub>Guided route in the illustrative KYN station model.</sub></td>
      <td align="center" valign="top"><strong>Rescue and Plan B</strong><br><img src="docs/screenshots/rescue-plan-b.png" width="220" alt="Alternative train options with estimated spare transfer time"><br><sub>Candidate recovery trains with operation and ticket caveats.</sub></td>
    </tr>
    <tr>
      <td align="center" valign="top"><strong>Porter assistance</strong><br><img src="docs/screenshots/porter-assistance.png" width="220" alt="Porter assistance screen showing unknown platforms and assistance limitations"><br><sub>Assistance is simulated; real porter booking is unavailable.</sub></td>
      <td align="center" valign="top"><strong>Shared journey</strong><br><img src="docs/screenshots/shared-journey.png" width="220" alt="Read-only family journey sharing with expiry and revoke controls"><br><sub>Expiring, revocable read-only journey access.</sub></td>
    </tr>
  </tbody>
</table>

Guided replay uses synthetic railway observations. Station routes are illustrative and not physically validated.

## Product workflow

![FogMode product workflow](docs/diagrams/product-workflow.svg)

1. Plan a dated two-leg journey and set passenger preferences.
2. Resolve timetable, cached, live (when enabled), or replay evidence.
3. Estimate transfer time and assess the connection buffer with uncertainty.
4. Monitor due journeys and surface material changes with an explanation.
5. Compare guidance, simulated assistance, and feasible Plan B options.

## System architecture

### Team architecture overview

<p align="center">
  <img src="docs/diagrams/aws-architecture-overview.jpg" width="960" alt="Team Mirai Devs serverless architecture overview for FogMode">
</p>

This team-provided overview shows the passenger request path, frontend delivery, scheduled monitoring, shared decision engine, and platform foundation.

### Architecture defined by the current SAM template

![FogMode AWS system architecture](docs/diagrams/system-architecture.svg)

The React PWA is hosted on AWS Amplify. API Gateway routes requests to the Journey API Lambda; EventBridge invokes the Monitor Lambda on a one-minute schedule when monitoring is enabled. Both use shared Python decision code and DynamoDB. SNS publication and live RailRadar refresh are configuration-gated. CloudWatch receives Lambda logs. The live provider path is quota guarded and off by default.

The supplied overview includes S3 under deployment artifacts. S3 is not provisioned by the current `template.yaml`; the timetable dataset used by the Lambda is packaged with the function. The SVG above reflects the current template resources.

## AWS integration

### AWS open-source tools

| Tool | How FogMode uses it |
| --- | --- |
| [AWS Serverless Application Model (SAM) and SAM CLI](https://github.com/aws/aws-sam-cli) | The open-source SAM CLI validates, builds, and deploys the serverless backend described in `template.yaml`. The SAM template declares the HTTP API, Lambda functions, DynamoDB tables, schedule, and permissions as code. |
| [Boto3, the AWS SDK for Python](https://github.com/boto/boto3) | The Python backend uses Boto3 clients and DynamoDB resource access for journey persistence, cached train snapshots, quota coordination, and optional alert publication. |

### AWS services and their roles

| Service | FogMode use | Why it fits |
| --- | --- | --- |
| AWS Amplify Hosting | Hosts the Vite frontend and runs the configured frontend build. | Connects the web app build and static hosting to the repository deployment workflow. |
| Amazon API Gateway (HTTP API) | Exposes the versioned `/v1` backend API with CORS and throttling. | Provides a managed HTTPS entry point for browser requests and central API limits. |
| AWS Lambda | Runs the journey API and scheduled monitoring worker. | Keeps request handling and background journey checks as separate event-driven functions without managing servers. |
| Amazon DynamoDB | Stores journeys, shared train-run cache/leases, activity, quota, alerts, sharing, assistance, and feedback records. | Supports direct key-based journey reads and conditional writes for idempotency, versions, and monitoring leases. |
| Amazon EventBridge schedule | Invokes monitoring every minute when `MonitorEnabled` is enabled; workers evaluate journeys that are due. | Runs scheduled checks while the passenger’s browser is closed and lets the worker process only due journeys. |
| Amazon SNS | Publishes material alerts when alert publication is enabled and a notification topic is configured. | Separates alert decisions from the configured delivery channel. |
| Amazon CloudWatch Logs | Receives API and monitor Lambda logs with seven-day retention in the template. | Gives operators a central place to inspect function activity and failures. |
| AWS Secrets Manager | Optional server-side storage for the RailRadar API key when a secret ARN is configured. | Keeps provider credentials out of frontend bundles and source code. |
| AWS SAM / CloudFormation | Defines and deploys the serverless backend resources in `template.yaml`. | Makes backend resources and function configuration repeatable from the repository. |

### AWS learning and growth

Building FogMode gave the team practical experience turning a web prototype into an event-driven AWS system. We learned to separate passenger API requests from background monitoring, use DynamoDB conditional writes and leases to coordinate updates, and gate provider calls and notifications behind explicit configuration. Defining the backend in SAM also taught us to make infrastructure repeatable and review function permissions, schedules, and environment settings together. Cloud replay checks and CloudWatch logs helped us connect local decision logic to deployed behavior and investigate failures. These lessons shaped a safer design: show evidence freshness, keep live integrations disabled until configured, and label replay data clearly.

## Engineering highlights

- **Evidence-aware risk:** uses dated arrival/departure snapshots, freshness, uncertainty bounds, and explicit unknown states. Numeric miss probability remains null unless calibrated evidence is available.
- **Passenger-aware transfer:** estimates a duration range using mobility, luggage, station familiarity, route accessibility, and boarding/alighting margins.
- **Dijkstra routing:** the routing utility filters unverified, closed, and inaccessible edges. The current KYN endpoint uses an illustrative synthetic graph in replay mode, not surveyed station data.
- **Adaptive monitoring:** a shared scheduled worker claims due journeys and applies bounded refresh timing and quota-aware shared train caching.
- **Action and recovery:** ranks feasible rescue options and searches dated onward timetable candidates. Switching a journey changes what FogMode monitors; it does not book a ticket.
- **Offline and shared journeys:** the frontend caches last-known content for offline viewing. Share links are expiring and read-only; cached information is not presented as a fresh update.

## Tech stack

| Frontend | Backend | Cloud and delivery | Visualization and offline |
| --- | --- | --- | --- |
| React 19, TypeScript, Vite, Tailwind CSS, React Router | Python 3.12, Pydantic 2, httpx, pytest | AWS Amplify, API Gateway, Lambda, DynamoDB, EventBridge, SNS, CloudWatch, SAM | Three.js, React Three Fiber, Leaflet, service worker, IndexedDB |

## Challenges and learnings

- **Uncertain or incomplete railway data:** normalize evidence and timestamps, retain provenance/freshness, and return `UNKNOWN` when a safe estimate cannot be supported.
- **Passenger transfer time is not a fixed constant:** include profile and route constraints, then expose a range instead of a falsely precise promise.
- **Monitoring must work without an open browser:** separate the scheduled worker from frontend polling and coordinate refreshes with leases and a shared quota ledger.
- **A route graph can look connected while being unsafe:** Dijkstra only accepts verified edges; the current demo graph remains explicitly synthetic.
- **A timetable alternative is not a reservation:** show feasibility separately from ticket availability and require passenger confirmation before switching the monitored journey.

## Testing and limitations

The repository contains Python unit and integration suites under `tests/`, plus a TypeScript/Vite production build. The current project test count is **638 passing backend tests**. The release notes in `docs/API_CONTRACT.md` record 592 local automated tests and 19 cloud product integration checks from an earlier release; that count predates the current reported total.

Current boundaries:

- Replay observations are synthetic. Live two-leg cloud monitoring is unverified and disabled by default.
- Timetable candidates do not prove that a train operates on the selected date or that tickets are available.
- KYN station routing is illustrative and not physically validated.
- Porter assistance is a simulation; railway ticket purchase and real porter dispatch are not provided.
- Third-party timetable redistribution and empirical risk calibration remain limited by source provenance and permissions.

## Installation and setup

### Repository map

```text
backend/          API/monitor handlers, models, railway adapters, risk and journey services
data/             Scenarios, source notes, preprocessing scripts, and station assets
docs/             Architecture, API contract, algorithms, data notes, and diagrams
frontend/         React PWA
infrastructure/   Lambda packaging support
tests/            Backend unit and integration suites
template.yaml     AWS SAM backend infrastructure
amplify.yml       AWS Amplify frontend build settings
```

### Frontend

Requirements: Node.js and npm. The browser app expects a backend API base URL for API-backed flows.

```powershell
cd frontend
npm ci
"VITE_API_BASE_URL=https://<api-id>.execute-api.<region>.amazonaws.com" | Out-File -Encoding ascii .env.local
npm run dev
```

For a production build:

```powershell
npm run build
```

### Backend and AWS

Requirements: Python 3.12, AWS CLI credentials for the target account, and AWS SAM CLI. Install dependencies and run the API locally with SAM:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r backend\requirements.txt -r requirements-dev.txt
sam validate --template-file template.yaml
sam build --template-file template.yaml
```

Deploy only after supplying the account-specific parameters and reviewing the target stack:

```powershell
sam deploy --guided --template-file template.yaml
```

See [API contract](docs/API_CONTRACT.md), [architecture](docs/ARCHITECTURE.md), and [data notes](docs/DATA_SOURCES.md) for routes, configuration, and source limitations. `LiveEnabled`, `MonitorEnabled`, `AlertsEnabled`, and `ReplayEnabled` are explicit template controls; check their values and required resources before deployment.

## Future scope

- Validate station graphs and accessible routes with on-site evidence.
- Calibrate risk ranges against licensed, timestamped observations and publish measured evaluation results.
- Complete a permitted live two-leg monitoring workflow with clear provider freshness and quota reporting.
- Add confirmed railway and porter-provider integrations where APIs and operational agreements exist.
- Improve offline synchronization, consent controls, and passenger-feedback review.

## Team

**Team Mirai Devs** · AWS Winter Hacks 2026

| Team member | Role | Key contributions |
| --- | --- | --- |
| Kajol Khatri | Full-Stack Development & System Integration | Built the personalized journey planner and active monitoring dashboard; integrated dynamic Plan B switching and guided simulation; connected frontend and backend flows and supported production deployment. |
| Janvi Matani | AWS Cloud Architecture & Backend Engineering | Designed the serverless architecture and backend workflows using Lambda, API Gateway, DynamoDB, and EventBridge; worked on railway data integration and secure cloud infrastructure. |
| Sakshi Pandey | Decision Intelligence & Passenger Experience | Worked on connection-risk assessment and personalized transfer estimates; contributed alternative train recommendations, accessibility features, porter assistance, and scenario testing. |

**Demo video:** [Watch the FogMode demo on YouTube](https://youtu.be/vgPbdOJRe8Q).

---

FogMode is a hackathon prototype. Always verify train operation, platform information, and ticket availability with official railway sources before travel.
