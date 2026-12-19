# FogMode frontend

React + TypeScript + Vite application. The first screen is the responsive homepage; other sidebar destinations are intentionally scaffolded so the pages can be implemented one at a time.

## Run locally

```bash
npm install
npm run dev
```

Set `VITE_API_BASE_URL` to the deployed API Gateway base URL when the backend is ready. The current homepage does not call the API; its journey search clearly reports that live search is not connected yet.

## Structure

```text
src/
├── api/                 # Typed API client and shared frontend response types
├── components/
│   ├── hero/             # Three.js globe + orbiting train scene and scene styles
│   ├── home/             # Homepage-only journey search component/styles
│   └── layout/           # Responsive application shell and navigation
├── data/                 # Navigation and other static UI configuration
├── pages/                # Route-level screens
└── styles/               # Design tokens and global styles
```

## UI conventions

- Use `pages/` for route-level composition and `components/` for reusable sections.
- Keep component styles beside the component or feature; keep color, typography and global rules in `styles/`.
- Keep API calls in `api/`, then use TanStack Query hooks for server state when endpoints are integrated.
- The 3D hero is a procedural, low-detail Three.js scene. It is decorative and explicitly labelled illustrative; it is not a live map. It uses capped device pixel ratio and a low-power rendering preference. Respect reduced-motion settings and retain the CSS fallback.
- Do not put live train data, API credentials, or claims of guaranteed connections into the UI without corresponding backend evidence.

## Build

```bash
npm run build
```
