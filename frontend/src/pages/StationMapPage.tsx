import { useEffect, useMemo, useState } from 'react';
import { ArrowRight, Clock3, Footprints, Layers, Map, MoveHorizontal, RotateCcw, Ruler, Volume2 } from 'lucide-react';
import { KYN_COACHES, formatDuration } from '../data/fogmodeData';
import { useJourney } from '../context/JourneyContext';
import { LiveTrainMap } from '../components/maps/LiveTrainMap';
import { CameraTarget, KynStation3D } from '../components/station/KynStation3D';
import { KynBlueprint2D } from '../components/station/KynBlueprint2D';
import { ApiError, getNavigationRoute } from '../api/client';

const SCALE_X = 1;
const stationX = (meters: number) => (meters - 292.5) * SCALE_X;
const PF_Z: Record<string, number> = { '1A': -26.5, '2': -2.0, '4': 22.8, '7': 47.6 };

interface GuideStep {
  num: number;
  text: string;
  camera: { position: [number, number, number]; target: [number, number, number] };
}

export function StationMapPage() {
  const {
    inboundPlatform, setInboundPlatform, outboundPlatform, setOutboundPlatform,
    inboundCoach, setInboundCoach, outboundCoach, setOutboundCoach,
    transfer,
    profile,
  } = useJourney();

  const [view, setView] = useState<'3d' | 'live' | 'blueprint'>('3d');
  const [activeStep, setActiveStep] = useState(0);
  const [cameraGoal, setCameraGoal] = useState<CameraTarget | null>(null);
  const [speaking, setSpeaking] = useState(false);
  const [apiRoute, setApiRoute] = useState<Record<string, unknown> | null>(null);
  const [apiRouteError, setApiRouteError] = useState('');

  useEffect(() => {
    const platformCode = (platform: string) => platform === '2' || platform === '3' ? '2' : platform === '4' || platform === '5' ? '4' : platform === '7' || platform === '6' ? '7' : null;
    const fromCode = platformCode(inboundPlatform);
    const toCode = platformCode(outboundPlatform);
    if (!fromCode || !toCode) {
      setApiRoute(null);
      setApiRouteError('The backend demo route supports platforms 2, 4 and 7.');
      return;
    }
    let cancelled = false;
    getNavigationRoute({ station: 'KYN', from_platform: fromCode, to_platform: toCode, avoid_stairs: profile.avoidStairs })
      .then((route) => { if (!cancelled) { setApiRoute(route); setApiRouteError(''); } })
      .catch((error: unknown) => { if (!cancelled) { setApiRoute(null); setApiRouteError(error instanceof ApiError ? error.message : 'Could not load the simulated route from AWS.'); } });
    return () => { cancelled = true; };
  }, [inboundPlatform, outboundPlatform, profile.avoidStairs]);

  const fromKey = inboundPlatform === '1' || inboundPlatform === '1A' ? '1A' : inboundPlatform === '3' || inboundPlatform === '2' ? '2' : inboundPlatform === '5' || inboundPlatform === '4' ? '4' : '7';
  const toKey = outboundPlatform === '1' || outboundPlatform === '1A' ? '1A' : outboundPlatform === '3' || outboundPlatform === '2' ? '2' : outboundPlatform === '5' || outboundPlatform === '4' ? '4' : '7';
  const fromCoach = KYN_COACHES.find((c) => c.code === inboundCoach) ?? KYN_COACHES[6];
  const toCoach = KYN_COACHES.find((c) => c.code === outboundCoach) ?? KYN_COACHES[7];
  const sameIsland = fromKey === toKey;
  const fobM = Math.abs(fromCoach.positionMeters - 330) + Math.abs(toCoach.positionMeters - 330) <= Math.abs(fromCoach.positionMeters - 155) + Math.abs(toCoach.positionMeters - 155) ? 330 : 155;
  const fobX = stationX(fobM);
  const sx = stationX(fromCoach.positionMeters);
  const ex = stationX(toCoach.positionMeters);
  const sz = PF_Z[fromKey];
  const ez = PF_Z[toKey];

  const steps: GuideStep[] = useMemo(() => {
    if (sameIsland) {
      return [
        {
          num: 1,
          text: `Exit Coach ${inboundCoach} on Platform ${inboundPlatform} and mind the 15–18cm footboard gap.`,
          camera: { position: [sx - 48, 36, sz + 58], target: [sx, 2, sz] },
        },
        {
          num: 2,
          text: `Walk ${transfer.alongDistanceM}m directly along Platform ${inboundPlatform} — no footbridge required.`,
          camera: { position: [(sx + ex) / 2 - 36, 52, sz + 78], target: [(sx + ex) / 2, 2, sz] },
        },
        {
          num: 3,
          text: `Arrive at Coach ${outboundCoach} boarding area on Platform ${outboundPlatform}.`,
          camera: { position: [ex + 48, 36, ez + 58], target: [ex, 2, ez] },
        },
      ];
    }
    const modeWord = transfer.usesLift ? 'glass elevator' : 'stairs';
    return [
      {
        num: 1,
        text: `Exit coach ${inboundCoach} on Platform ${inboundPlatform}, head toward the ${transfer.fobName.split(' (')[0]} ${modeWord}.`,
        camera: { position: [sx - 52, 40, sz + 64], target: [sx, 2.5, sz] },
      },
      {
        num: 2,
        text: `Take the ${transfer.usesLift ? 'elevator (step-free)' : 'stairs or elevator'} up to the Main Overbridge concourse.`,
        camera: { position: [fobX + 58, 38, sz + 48], target: [fobX, 6, sz] },
      },
      {
        num: 3,
        text: `Walk across the truss footbridge (${transfer.crossDistanceM}m) following 'Platform ${outboundPlatform}' signage.`,
        camera: { position: [fobX - 78, 56, (sz + ez) / 2 + 76], target: [fobX, 8, (sz + ez) / 2] },
      },
      {
        num: 4,
        text: `Take the descending ${modeWord} labeled 'Platform ${outboundPlatform}'.`,
        camera: { position: [fobX + 58, 36, ez + 54], target: [fobX, 6, ez] },
      },
      {
        num: 5,
        text: `Arrive at Platform ${outboundPlatform}. Your connecting train boards near Coach ${outboundCoach}.`,
        camera: { position: [ex + 50, 38, ez + 62], target: [ex, 2.5, ez] },
      },
    ];
  }, [sameIsland, inboundCoach, outboundCoach, inboundPlatform, outboundPlatform, transfer, sx, ex, sz, ez, fobX]);

  const safeIdx = Math.min(activeStep, steps.length - 1);

  const selectStep = (idx: number) => {
    setActiveStep(idx);
    setView('3d');
    const s = steps[idx];
    if (s) setCameraGoal({ ...s.camera, token: Date.now() });
  };

  const nextInstruction = () => {
    selectStep((safeIdx + 1) % steps.length);
  };

  const speakCurrentStep = () => {
    if (!('speechSynthesis' in window)) return;
    window.speechSynthesis.cancel();
    const text = `Step ${steps[safeIdx].num}. ${steps[safeIdx].text}`;
    const utter = new SpeechSynthesisUtterance(text);
    utter.rate = 0.96;
    utter.onend = () => setSpeaking(false);
    utter.onerror = () => setSpeaking(false);
    setSpeaking(true);
    window.speechSynthesis.speak(utter);
  };

  return (
    <div className="fm-page">
      <div className="fm-header">
        <div>
          <span className="fm-header__eyebrow">Kalyan Junction (KYN) · Satellite + PBR 3D & Live Radar</span>
          <h1>Station transfer guide</h1>
          <p>
            Switch between the interactive 3D architectural station model, live GPS train map, and 2D measured scale plan showing real platform lengths and track gaps.
          </p>
        </div>

        <div className="fm-tabs" role="tablist" aria-label="Map view mode">
          <button type="button" role="tab" aria-selected={view === 'live'} className={`fm-tab${view === 'live' ? ' fm-tab--active' : ''}`} onClick={() => setView('live')}>
            <Map size={14} /> Live Trains
          </button>
          <button type="button" role="tab" aria-selected={view === '3d'} className={`fm-tab${view === '3d' ? ' fm-tab--active' : ''}`} onClick={() => setView('3d')}>
            <Layers size={14} /> 3D Station
          </button>
          <button type="button" role="tab" aria-selected={view === 'blueprint'} className={`fm-tab${view === 'blueprint' ? ' fm-tab--active' : ''}`} onClick={() => setView('blueprint')}>
            <Ruler size={14} /> Scale Plan
          </button>
        </div>
      </div>

      <div className="fm-split-main" style={{ gridTemplateColumns: 'minmax(0, 1.75fr) minmax(300px, 0.85fr)' }}>
        <div>
          {view === '3d' && <KynStation3D cameraGoal={cameraGoal} onSwitchTo2D={() => setView('blueprint')} />}
          {view === 'live' && <LiveTrainMap />}
          {view === 'blueprint' && <KynBlueprint2D />}

          {/* 4 clean endpoint cards directly beneath the 3D scene matching the reference UI */}
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))', gap: 12, marginTop: 14 }}>
            <label className="fm-card" style={{ padding: '12px 14px', display: 'grid', gap: 6, cursor: 'pointer' }}>
              <span style={{ fontSize: 10, fontWeight: 800, letterSpacing: '0.08em', color: '#6b7885', textTransform: 'uppercase' }}>Inbound PF</span>
              <select value={inboundPlatform} onChange={(e) => { setInboundPlatform(e.target.value); setActiveStep(0); }} style={{ border: 0, background: 'transparent', fontSize: 14, fontWeight: 800, color: '#142230', outline: 0, cursor: 'pointer' }}>
                <option value="1A">PF 1 / 1A (552m)</option>
                <option value="2">PF 2 / 3 (370m)</option>
                <option value="4">PF 4 / 5 (568m)</option>
                <option value="7">PF 6 / 7 (585m)</option>
              </select>
            </label>
            <label className="fm-card" style={{ padding: '12px 14px', display: 'grid', gap: 6, cursor: 'pointer' }}>
              <span style={{ fontSize: 10, fontWeight: 800, letterSpacing: '0.08em', color: '#6b7885', textTransform: 'uppercase' }}>Alight Coach</span>
              <select value={inboundCoach} onChange={(e) => { setInboundCoach(e.target.value); setActiveStep(0); }} style={{ border: 0, background: 'transparent', fontSize: 14, fontWeight: 800, color: '#142230', outline: 0, cursor: 'pointer' }}>
                {KYN_COACHES.slice(0, 12).map((c) => <option key={c.code} value={c.code}>{c.code} ({c.positionMeters}m)</option>)}
              </select>
            </label>
            <label className="fm-card" style={{ padding: '12px 14px', display: 'grid', gap: 6, cursor: 'pointer' }}>
              <span style={{ fontSize: 10, fontWeight: 800, letterSpacing: '0.08em', color: '#6b7885', textTransform: 'uppercase' }}>Outbound PF</span>
              <select value={outboundPlatform} onChange={(e) => { setOutboundPlatform(e.target.value); setActiveStep(0); }} style={{ border: 0, background: 'transparent', fontSize: 14, fontWeight: 800, color: '#142230', outline: 0, cursor: 'pointer' }}>
                <option value="1A">PF 1 / 1A (552m)</option>
                <option value="2">PF 2 / 3 (370m)</option>
                <option value="4">PF 4 / 5 (568m)</option>
                <option value="7">PF 6 / 7 (585m)</option>
              </select>
            </label>
            <label className="fm-card" style={{ padding: '12px 14px', display: 'grid', gap: 6, cursor: 'pointer' }}>
              <span style={{ fontSize: 10, fontWeight: 800, letterSpacing: '0.08em', color: '#6b7885', textTransform: 'uppercase' }}>Board Coach</span>
              <select value={outboundCoach} onChange={(e) => { setOutboundCoach(e.target.value); setActiveStep(0); }} style={{ border: 0, background: 'transparent', fontSize: 14, fontWeight: 800, color: '#142230', outline: 0, cursor: 'pointer' }}>
                {KYN_COACHES.slice(0, 12).map((c) => <option key={c.code} value={c.code}>{c.code} ({c.positionMeters}m)</option>)}
              </select>
            </label>
          </div>
        </div>

        {/* Crisp right-hand Transfer Guide card matching the reference screenshot */}
        <aside className="fm-card" style={{ padding: 20 }}>
          <h2 style={{ margin: '0 0 12px', fontSize: 16.5, fontWeight: 800, letterSpacing: '-0.02em', color: '#142230' }}>
            Transfer Guide: Platform {inboundPlatform} → Platform {outboundPlatform}
          </h2>

          {/* Summary info box */}
          <div style={{ padding: '12px 14px', borderRadius: 11, background: '#f3f6fa', border: '1px solid #dbe4ee', marginBottom: 18 }}>
            <div style={{ fontSize: 12.5, fontWeight: 700, color: '#1d2d3e', marginBottom: 6 }}>
              Route: PF {inboundPlatform} to PF {outboundPlatform} via {sameIsland ? 'Same Island' : transfer.fobName.split(' (')[0]}
            </div>
            <div style={{ display: 'grid', gap: 4, fontSize: 12, color: '#475569' }}>
              <span style={{ display: 'inline-flex', alignItems: 'center', gap: 7 }}><Clock3 size={13} color="#2454e8" /> <strong>{formatDuration(transfer.guidedTotalSec)}</strong> estimated</span>
              <span style={{ display: 'inline-flex', alignItems: 'center', gap: 7 }}><MoveHorizontal size={13} color="#2454e8" /> {transfer.walkDistanceM} m total walk</span>
              <span style={{ display: 'inline-flex', alignItems: 'center', gap: 7 }}><Footprints size={13} color="#2454e8" /> {sameIsland ? 'Level walk · no stairs' : transfer.usesLift ? 'Elevator / lift (step-free)' : '1 flight of stairs (elevator available)'}</span>
            </div>
          </div>

          <div style={{ padding: '11px 13px', borderRadius: 10, background: '#fff8e3', border: '1px solid #ebd498', marginBottom: 14, fontSize: 12 }} aria-live="polite">
            <strong>Backend route: {String(apiRoute?.status ?? (apiRouteError ? 'Unavailable' : 'Loading'))}</strong>
            <div style={{ marginTop: 4 }}>{apiRouteError || (apiRoute ? String(apiRoute.disclaimer) : 'Requesting the KYN demo route from AWS…')}</div>
            {apiRoute && <div style={{ marginTop: 4 }}>Backend estimate: {apiRoute.duration_seconds == null ? 'Unknown' : formatDuration(Number(apiRoute.duration_seconds))} · {String(apiRoute.distance_m ?? 'Unknown')} m · Physically verified: No</div>}
            {Array.isArray(apiRoute?.instructions) && <ol style={{ margin: '6px 0 0', paddingLeft: 18 }}>{(apiRoute.instructions as string[]).map((instruction, index) => <li key={`${index}-${instruction}`}>{instruction}</li>)}</ol>}
          </div>

          {/* Interactive numbered step list with vertical rail */}
          <div style={{ display: 'grid', gap: 0, position: 'relative' }}>
            {steps.map((s, idx) => {
              const active = idx === safeIdx;
              const isLast = idx === steps.length - 1;
              return (
                <button
                  key={s.num}
                  type="button"
                  onClick={() => selectStep(idx)}
                  style={{
                    display: 'grid',
                    gridTemplateColumns: '28px 1fr',
                    gap: 11,
                    textAlign: 'left',
                    padding: '9px 8px',
                    border: 0,
                    borderRadius: 10,
                    background: active ? '#eef3ff' : 'transparent',
                    cursor: 'pointer',
                    position: 'relative',
                    transition: 'background 0.15s',
                  }}
                >
                  <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center' }}>
                    <span
                      style={{
                        width: 24,
                        height: 24,
                        borderRadius: '50%',
                        display: 'grid',
                        placeItems: 'center',
                        fontSize: 11.5,
                        fontWeight: 800,
                        background: active ? '#2454e8' : '#eef2f6',
                        color: active ? '#ffffff' : '#536273',
                        border: active ? '2px solid #2454e8' : '1px solid #d4dde8',
                        flexShrink: 0,
                      }}
                    >
                      {s.num}
                    </span>
                    {!isLast && <span style={{ width: 1.5, flex: 1, minHeight: 16, background: '#dbe4ee', marginTop: 3 }} />}
                  </div>
                  <div style={{ paddingTop: 2 }}>
                    <div style={{ fontSize: 12, fontWeight: 700, color: active ? '#17389e' : '#263647' }}>Step {s.num}</div>
                    <div style={{ fontSize: 12, color: active ? '#243c7a' : '#556577', lineHeight: 1.45, marginTop: 2 }}>{s.text}</div>
                  </div>
                </button>
              );
            })}
          </div>

          <div style={{ display: 'grid', gap: 8, marginTop: 18 }}>
            <button
              type="button"
              className="button"
              onClick={nextInstruction}
              style={{ width: '100%', background: '#2454e8', color: '#ffffff', minHeight: 42, borderRadius: 9, fontSize: 13 }}
            >
              <span>{safeIdx === steps.length - 1 ? 'Restart route guide' : 'Next instruction'}</span>
              {safeIdx === steps.length - 1 ? <RotateCcw size={14} /> : <ArrowRight size={15} />}
            </button>

            <button
              type="button"
              className="button button--outline"
              onClick={speakCurrentStep}
              style={{ width: '100%', minHeight: 40, borderRadius: 9, fontSize: 12.5, background: '#fff' }}
            >
              <Volume2 size={14} />
              <span>{speaking ? 'Speaking step…' : 'Repeat audio / instruction'}</span>
            </button>
          </div>
        </aside>
      </div>
    </div>
  );
}
