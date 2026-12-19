import { Clock3, Database, MapPinned, ShieldCheck } from 'lucide-react';

export function HelpPage() {
  const items = [
    {
      icon: ShieldCheck,
      title: 'How connection risk is calculated',
      body: 'FogMode compares absolute UTC timestamps of both trains (never time-of-day strings alone) against your personalized transfer duration (alighting + walking + lift/FOB + boarding margin). When uncertainty intervals cross zero, it flags risk clearly instead of inventing a fake probability.',
    },
    {
      icon: Clock3,
      title: 'Data freshness & provenance labels',
      body: 'Every screen separates LIVE observations, PREDICTED ETAs, CACHED fallbacks, TIMETABLE schedules, and REPLAY simulations. If live data is stale or missing, FogMode displays its age rather than pretending it is fresh.',
    },
    {
      icon: MapPinned,
      title: 'OpenStreetMap & OpenRailwayMap attribution',
      body: 'Station platform polygons and gap measurements for Kalyan Junction (KYN) are derived from OpenStreetMap Overpass data (© OpenStreetMap contributors, ODbL). Candidate pedestrian paths remain marked UNVERIFIED until field-validated.',
    },
    {
      icon: Database,
      title: 'Tickets & porter assistance caveat',
      body: 'Switching to a Plan B train updates monitoring only — it does not book or hold a railway ticket. Always verify seat availability on IRCTC. Porter workflows shown in prototype mode are simulated only.',
    },
  ];

  return (
    <div className="fm-page">
      <div className="fm-header">
        <div>
          <span className="fm-header__eyebrow">Documentation & Data Transparency</span>
          <h1>Help & how FogMode works</h1>
          <p>FogMode is designed to protect the connection, not merely track one train. Every recommendation is explainable, uncertainty-aware, and grounded in available evidence.</p>
        </div>
      </div>

      <div className="fm-grid-2">
        {items.map(({ icon: Icon, title, body }) => (
          <article key={title} className="fm-card">
            <span className="coming-soon__icon" style={{ marginBottom: 14, width: 42, height: 42, borderRadius: 11 }}>
              <Icon size={19} />
            </span>
            <h2 className="fm-card__title" style={{ fontSize: 16.5, marginBottom: 7 }}>{title}</h2>
            <p style={{ margin: 0, fontSize: 13.5, color: 'var(--muted)', lineHeight: 1.62 }}>{body}</p>
          </article>
        ))}
      </div>
    </div>
  );
}