import {
  Component,
  lazy,
  Suspense,
  useEffect,
  useMemo,
  useState,
} from 'react';

import type { ReactNode } from 'react';

import {
  Accessibility,
  ArrowLeft,
  ArrowRight,
  Box,
  CheckCircle2,
  Footprints,
  LocateFixed,
  Map,
  Pause,
  Play,
  RefreshCw,
  Volume2,
  WifiOff,
} from 'lucide-react';

import { Link } from 'react-router-dom';

import { ApiError, getNavigationRoute } from '../api/client';

import type {
  JourneyResponse,
  NavigationResponse,
  ScenePoint,
} from '../api/types';

import type {
  CameraTarget,
} from '../components/station/KynStation3D';

import {
  GuidedStationMap,
} from '../components/station/GuidedStationMap';

import { useJourney } from '../context/JourneyContext';
import { useJourneyMonitor } from '../utils/useJourneyMonitor';
import { formatIst, formatSeconds } from '../utils/format';

import {
  loadRoute,
  sampleSegment,
  saveRoute,
  validRoute,
} from '../utils/guidedNavigation';

import type { RouteQuery } from '../utils/guidedNavigation';

import './guidedNavigation.css';

const StationModel = lazy(() =>
  import('../components/station/KynStation3D').then(module => ({
    default: module.KynStation3D,
  })),
);

const PLATFORMS = ['2', '4', '7'];

class ModelBoundary extends Component<
  { children: ReactNode; fallback: ReactNode },
  { failed: boolean }
> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  render() {
    return this.state.failed ? this.props.fallback : this.props.children;
  }
}

function GuidedNavigation({
  journey,
  from,
  destination,
  initialAvoidStairs,
}: {
  journey?: JourneyResponse;
  from: string;
  destination: string;
  initialAvoidStairs: boolean;
}) {
  const [fromPlatform, setFromPlatform] = useState(from);
  const [toPlatform, setToPlatform] = useState(destination);
  const [avoidStairs, setAvoidStairs] = useState(initialAvoidStairs);

  const [startNode, setStartNode] = useState<string>();
  const [route, setRoute] = useState<NavigationResponse | null>(null);
  const [view, setView] = useState<'3d' | '2d'>(
    navigator.onLine ? '3d' : '2d',
  );

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [savedAt, setSavedAt] = useState<number | null>(null);
  const [offlineRoute, setOfflineRoute] = useState(false);
  const [online, setOnline] = useState(navigator.onLine);
  const [requestVersion, setRequestVersion] = useState(0);

  const [progress, setProgress] = useState({ step: 0, fraction: 0 });
  const [running, setRunning] = useState(false);
  const [voice, setVoice] = useState(true);
  const [follow, setFollow] = useState(true);
  const [cameraReset, setCameraReset] = useState(0);
  const [rerouting, setRerouting] = useState('');

  const [reportedDestination, setReportedDestination] = useState(destination);

  const speechAvailable = 'speechSynthesis' in window;

  const checkpoint = route?.path[
    Math.min(progress.step, route.path.length - 1)
  ];

  const segment = route?.segments[progress.step];
  const completed = !!route
    && route.status === 'SIMULATED'
    && progress.step >= route.segments.length;

  const point: ScenePoint | null = segment
    ? sampleSegment(segment, progress.fraction)
    : checkpoint
      ? route?.nodes[checkpoint]?.scene_position ?? null
      : null;

  const query = useMemo<RouteQuery>(() => ({
    station: 'KYN',
    from_platform: fromPlatform,
    to_platform: toPlatform,
    avoid_stairs: avoidStairs,
    journey_id: journey?.journey_id,
    start_node: startNode,
  }), [
    fromPlatform,
    toPlatform,
    avoidStairs,
    journey?.journey_id,
    startNode,
  ]);

  useEffect(() => {
    const handleOnline = () => setOnline(true);
    const handleOffline = () => {
      setOnline(false);
      setOfflineRoute(true);
      setView('2d');
    };

    window.addEventListener('online', handleOnline);
    window.addEventListener('offline', handleOffline);

    return () => {
      window.removeEventListener('online', handleOnline);
      window.removeEventListener('offline', handleOffline);
    };
  }, []);

  // A monitored platform change invalidates the old destination.
  // Resume from the last simulated checkpoint, not invented GPS.
  useEffect(() => {
    if (reportedDestination === destination) return;

    setReportedDestination(destination);
    setRunning(false);
    setStartNode(checkpoint);
    setToPlatform(destination);
    setRerouting(
      'Reported platform changed. Updating from the last replay checkpoint.',
    );
  }, [destination, reportedDestination, checkpoint]);

  useEffect(() => {
    let cancelled = false;
    const controller = new AbortController();

    setRoute(null);
    setRunning(false);
    setProgress({ step: 0, fraction: 0 });
    setError('');
    setOfflineRoute(false);
    setSavedAt(null);
    setLoading(true);

    const timeout = window.setTimeout(
      () => controller.abort(),
      9000,
    );

    async function load() {
      try {
        if (!navigator.onLine) throw new Error('Offline');

        const result = await getNavigationRoute(query, controller.signal);

        if (!validRoute(result)) {
          throw new Error('The navigation service needs an update.');
        }

        if (cancelled) return;

        setRoute(result);
        setSavedAt(Date.now());
        saveRoute(query, result);
      } catch (cause) {
        if (cancelled) return;

        // An explicitly rejected request must not use saved data.
        const denied = cause instanceof ApiError
          && cause.status >= 400 && cause.status < 500;

        const cached = denied ? null : loadRoute(query);

        if (cached) {
          setRoute(cached.route);
          setOfflineRoute(true);
          setSavedAt(cached.savedAt);
          setView('2d');
        } else {
          setError(
            denied && cause instanceof Error
              ? cause.message
              : navigator.onLine
                ? 'Directions could not be downloaded. Please try again.'
                : 'No directions for this route are saved on this device.',
          );
        }
      } finally {
        clearTimeout(timeout);
        if (!cancelled) setLoading(false);
      }
    }

    void load();

    return () => {
      cancelled = true;
      clearTimeout(timeout);
      controller.abort();
    };
  }, [query, requestVersion]);

  useEffect(() => {
    if (!running || !segment) return;

    // Compressed demonstration time, not real walking speed.
    const seconds = Math.min(
      8,
      Math.max(3, segment.duration_seconds / 60),
    );

    const timer = window.setInterval(() => {
      if (document.hidden) return;

      setProgress(previous => {
        const fraction = previous.fraction + 0.1 / seconds;

        return fraction >= 1
          ? { step: previous.step + 1, fraction: 0 }
          : { ...previous, fraction };
      });
    }, 100);

    return () => clearInterval(timer);
  }, [running, segment]);

  useEffect(() => {
    if (completed) setRunning(false);
  }, [completed]);

  const instruction = completed
    ? `Reached platform ${toPlatform} in the walkthrough.`
    : segment?.instruction ?? 'Preparing your directions';

  function speak(message: string) {
    if (!speechAvailable) return;

    window.speechSynthesis.cancel();

    const utterance = new SpeechSynthesisUtterance(message);
    utterance.lang = 'en-IN';
    utterance.rate = 0.92;
    window.speechSynthesis.speak(utterance);
  }

  useEffect(() => {
    if (!running || !voice || !speechAvailable || !segment) return;

    const speech = new SpeechSynthesisUtterance(segment.instruction);
    speech.lang = 'en-IN';
    speech.rate = 0.92;

    window.speechSynthesis.cancel();
    window.speechSynthesis.speak(speech);

    return () => window.speechSynthesis.cancel();
  }, [running, voice, segment, speechAvailable]);

  useEffect(() => {
    return () => {
      if (speechAvailable) window.speechSynthesis.cancel();
    };
  }, [speechAvailable]);

  const cameraGoal = useMemo<CameraTarget | null>(() => {
    if (!point || !follow) return null;

    const [x, y, z] = point;

    return {
      position: [x + 27, y + 28, z + 23],
      target: [x, y, z],
      token: Date.now() + cameraReset,
    };
  }, [point, follow, cameraReset]);

  function resetRoute() {
    setRunning(false);
    setStartNode(undefined);
    setToPlatform(destination);
    setRerouting('');
    setProgress({ step: 0, fraction: 0 });
    setRequestVersion(previous => previous + 1);
  }

  function changePlatform() {
    if (!checkpoint || loading || progress.fraction !== 0) return;

    const next = toPlatform === '7' ? '4' : '7';

    setRunning(false);
    setStartNode(checkpoint);
    setToPlatform(next);

    setRerouting(
      `Simulated platform change to ${next}. Recalculating from your checkpoint.`,
    );
  }

  const assessmentOutdated = !!journey && !!route
    && route.journey_version !== journey.version;

  const assessment = offlineRoute || assessmentOutdated
    ? null : route?.connection_assessment;

  const risk = assessment?.risk_level;
  const severe = risk === 'HIGH_RISK' || risk === 'LIKELY_INFEASIBLE';

  const modelFallback = route && (
    <div className="gn-card">
      <GuidedStationMap route={route} position={point} />
      <p>Using the lightweight map because 3D is unavailable.</p>
      <button className="gn-secondary" onClick={() => setView('2d')}>
        Continue with this map
      </button>
    </div>
  );

  return (
    <main className="gn-page">

      <header className="gn-heading">
        <Link to="/active" aria-label="Back to journey">
          <ArrowLeft size={23} />
        </Link>
        <h1>Station navigation</h1>
        <span className="gn-badge">Replay</span>
      </header>

      <section className="gn-journey">
        <small>Kalyan Junction · KYN</small>

        <div className="gn-platforms">
          <div>
            <small>Arrival platform</small>
            <strong>{fromPlatform}</strong>
          </div>

          <ArrowRight size={24} />

          <div>
            <small>Connecting platform</small>
            <strong>{toPlatform}</strong>
          </div>
        </div>

        <div className="gn-divider"/>

        {route && (
          <div className="gn-platforms">
            <div>
              <small>
                {startNode ? 'Remaining route' : 'Estimated transfer'}
              </small>
              <b>{formatSeconds(route.duration_seconds)}</b>
            </div>
            <div>
              <small>Route distance</small>
              <b>{route.distance_m == null
                ? 'Unknown' : `${Math.round(route.distance_m)} m`}</b>
            </div>
          </div>
        )}
      </section>

      {!journey && (
        <section className="gn-card gn-settings">
          <h3>Explore a station transfer</h3>

          <div className="gn-columns">
            <label>
              From platform
              <select value={fromPlatform}
                onChange={event => {
                  setStartNode(undefined);
                  setFromPlatform(event.target.value);
                }}>
                {PLATFORMS.map(platform =>
                  <option key={platform}>{platform}</option>,
                )}
              </select>
            </label>

            <label>
              To platform
              <select value={toPlatform}
                onChange={event => {
                  setStartNode(undefined);
                  setToPlatform(event.target.value);
                }}>
                {PLATFORMS.map(platform =>
                  <option key={platform}>{platform}</option>,
                )}
              </select>
            </label>
          </div>
        </section>
      )}

      <section className="gn-card gn-access">
        <Accessibility size={23} />

        <div>
          <strong>Stair-free route</strong>
          <p>
            {route?.stairs_excluded
              ? 'Stairs excluded from the simulated path.'
              : 'Use lifts instead of stairs when requested.'}
          </p>
        </div>

        <input
          aria-label="Avoid stairs"
          type="checkbox"
          checked={avoidStairs}
          disabled={!!journey && initialAvoidStairs}
          onChange={event => {
            setStartNode(undefined);
            setAvoidStairs(event.target.checked);
          }}
        />
      </section>

      {loading && (
        <section className="gn-card" role="status">
          Calculating your station route…
        </section>
      )}

      {error && (
        <section className="gn-warning" role="alert">
          <p>{error}</p>
          <button className="gn-secondary"
            onClick={() => setRequestVersion(value => value + 1)}>
            <RefreshCw size={17}/> Retry directions
          </button>
        </section>
      )}

      {offlineRoute && (
        <section className="gn-warning" role="status">
          <WifiOff size={20}/>
          <strong>Showing saved directions</strong>
          <p>
            The route was saved {formatIst(
              savedAt == null ? null : new Date(savedAt).toISOString(),
            )} IST. Updated platform information and risk are unavailable.
          </p>
        </section>
      )}

      {offlineRoute && online && (
        <button
          className="gn-secondary"
          disabled={running || progress.fraction !== 0}
          onClick={() => {
            setStartNode(checkpoint);
            setRequestVersion(value => value + 1);
          }}
        >
          <RefreshCw size={17}/> Reconnect and update directions
        </button>
      )}

      {rerouting && (
        <section className="gn-warning" role="status">
          {rerouting}
          <p>Replay preview only. This does not change your train booking.</p>
        </section>
      )}

      {route?.status === 'NO_ROUTE' && (
        <section className="gn-warning">
          <strong>No suitable route found</strong>
          <p>Do not assume lifts or other paths are available.</p>
        </section>
      )}

      {route?.status === 'SIMULATED' && (
        <>
          <section className="gn-instruction" aria-live="polite">
            {completed
              ? <CheckCircle2 size={32}/>
              : <Footprints size={32}/>}

            <div>
              <small>{completed ? 'Walkthrough complete'
                : `Step ${progress.step + 1} of ${route.segments.length}`}</small>
              <h2>{instruction}</h2>
              {!completed && segment && (
                <p>{formatSeconds(segment.duration_seconds)}
                  {' · '}{Math.round(segment.distance_m)} m</p>
              )}
            </div>

            <button
              aria-label="Read current instruction"
              disabled={!speechAvailable}
              onClick={() => speak(instruction)}
              className="gn-icon"
            >
              <Volume2 size={23}/>
            </button>
          </section>

          <div className="gn-tabs">
            <button
              aria-pressed={view === '3d'}
              onClick={() => setView('3d')}
            >
              <Box size={18}/> 3D station
            </button>

            <button
              aria-pressed={view === '2d'}
              onClick={() => setView('2d')}
            >
              <Map size={18}/> Light map
            </button>
          </div>

          <div className="gn-map-container">
            {view === '3d' ? (
              <ModelBoundary fallback={modelFallback}>
                <Suspense fallback={modelFallback}>
                  <StationModel
                    cameraGoal={cameraGoal}
                    routeLines={route.segments.map(item => item.scene_points)}
                    passengerPosition={point}
                    onSwitchTo2D={() => setView('2d')}
                  />
                </Suspense>
              </ModelBoundary>
            ) : (
              <GuidedStationMap route={route} position={point}/>
            )}
          </div>

          <div className="gn-legend">
            <span><i/> Simulated passenger</span>
            <span>Blue line: suggested route</span>
          </div>

          <div className="gn-controls">
            <button className="gn-secondary"
              onClick={() => {
                setFollow(value => !value);
                setCameraReset(value => value + 1);
              }}
              disabled={view !== '3d'}>
              <LocateFixed size={17}/>
              {follow ? 'Explore freely' : 'Follow position'}
            </button>

            <button className="gn-secondary"
              onClick={() => setVoice(value => !value)}
              disabled={!speechAvailable}>
              <Volume2 size={17}/> Voice {voice ? 'on' : 'off'}
            </button>
          </div>

          {!completed ? (
            <>
              <button
                className="gn-primary"
                onClick={() => setRunning(value => !value)}
              >
                {running ? <Pause size={20}/> : <Play size={20}/>}
                {running ? 'Pause walkthrough' :
                  progress.step || progress.fraction
                    ? 'Resume walkthrough'
                    : 'Start guided walkthrough'}
              </button>

              <button className="gn-secondary"
                onClick={() => {
                  setRunning(false);
                  setProgress(previous => ({
                    step: Math.min(previous.step + 1, route.segments.length),
                    fraction: 0,
                  }));
                }}>
                Next replay checkpoint <ArrowRight size={17}/>
              </button>
            </>
          ) : (
            <section className="gn-card gn-success">
              <CheckCircle2 size={25}/>
              <div>
                <strong>Transfer walkthrough complete</strong>
                <p>You've reached the destination in this simulation.</p>
              </div>
            </section>
          )}

          <section className="gn-card">
            <h2>Your directions</h2>

            {route.segments.map((item, index) => (
              <div className="gn-step" key={`${item.from}-${item.to}-${index}`}>
                <span className={index < progress.step ? 'done' :
                  index === progress.step ? 'current' : ''}>
                  {index < progress.step ? '✓' : index + 1}
                </span>

                <div>
                  <strong>{item.instruction}</strong>
                  <p>{formatSeconds(item.duration_seconds)}
                    {' · '}{Math.round(item.distance_m)} m</p>
                </div>
              </div>
            ))}
          </section>

          {assessmentOutdated && !offlineRoute && (
            <section className="gn-warning">
              <strong>Journey information has changed</strong>
              <p>Refresh the transfer estimate from your replay checkpoint.</p>
              <button
                className="gn-secondary"
                disabled={running || progress.fraction !== 0 || !online}
                onClick={() => {
                  setStartNode(checkpoint);
                  setRequestVersion(value => value + 1);
                }}
              >
                <RefreshCw size={17}/> Refresh transfer estimate
              </button>
            </section>
          )}

          {assessment && (
            <section className={severe ? 'gn-warning' : 'gn-card'}>
              <h2>Connection estimate</h2>
              <strong>{assessment.risk_level.replaceAll('_', ' ')}</strong>

              <div className="gn-columns">
                <div>
                  <small>Time between trains</small>
                  <h2>{formatSeconds(assessment.available_seconds)}</h2>
                </div>
                <div>
                  <small>Personalized transfer</small>
                  <h2>{formatSeconds(assessment.transfer.estimate_seconds)}</h2>
                </div>
              </div>

              <p>
                Estimated buffer: {formatSeconds(assessment.buffer_seconds)}.
                {' '}This is a simulated full-transfer assessment,
                not a new persisted monitoring decision.
              </p>

              {severe && (
                <Link to="/rescue" className="gn-primary">
                  Explore alternatives <ArrowRight size={18}/>
                </Link>
              )}
            </section>
          )}

          <section className="gn-card">
            <h2>Try a platform change</h2>
            <p>
              Pause at a checkpoint and simulate a change to the connecting
              platform.
            </p>

            <button
              className="gn-secondary"
              disabled={running || progress.fraction !== 0 || offlineRoute}
              onClick={changePlatform}
            >
              <RefreshCw size={17}/> Simulate platform change
            </button>

            <button className="gn-secondary" onClick={resetRoute}>
              Reset walkthrough
            </button>
          </section>
        </>
      )}

      <section className="gn-card gn-reliability">
        <strong>About these directions</strong>
        <p>
          Station geometry, walking movement and platform access are
          illustrative. Indoor GPS and real lift availability are not verified.
          Always check station announcements and staff instructions.
        </p>

        {savedAt && (
          <small>
            {offlineRoute ? 'Saved' : 'Route received'}:
            {' '}{formatIst(new Date(savedAt).toISOString())} IST
          </small>
        )}
      </section>

      <Link className="gn-secondary" to="/active">
        Return to journey dashboard
      </Link>

    </main>
  );
}

function LinkedNavigation({ id }: { id: string }) {
  const { setActiveJourney, activeJourney } = useJourney();
  const monitor = useJourneyMonitor(id, setActiveJourney);
  const [explore, setExplore] = useState(false);

  const journey = monitor.saved ?? (
    activeJourney?.journey_id === id ? activeJourney : null
  );

  const inbound = journey?.legs[0].interchange_snapshot?.platform;
  const outbound = journey?.legs[1].interchange_snapshot?.platform;

  const supported = !monitor.denied
    && journey?.status === 'ACTIVE'
    && journey.data_mode === 'REPLAY'
    && journey.connection_station === 'KYN'
    && !!inbound && PLATFORMS.includes(inbound)
    && !!outbound && PLATFORMS.includes(outbound);

  if (explore) {
    return <GuidedNavigation
      from="2"
      destination="7"
      initialAvoidStairs={false}
    />;
  }

  if (!supported || !journey || !inbound || !outbound) {
    return (
      <main className="gn-page">
        <header className="gn-heading">
          <Link to="/active"><ArrowLeft size={23}/></Link>
          <h1>Station navigation</h1>
        </header>

        <section className="gn-card">
          <h2>
            {journey
              ? 'Verified station directions unavailable'
              : 'Checking your journey'}
          </h2>
          <p>
            {journey
              ? `Your interchange is ${journey.connection_station}. We cannot confirm the physical transfer route for this journey.`
              : 'Waiting for journey information.'}
          </p>
          <p>You can explore a separate Kalyan station simulation.</p>

          <button className="gn-primary" onClick={() => setExplore(true)}>
            Explore Kalyan demo <ArrowRight size={18}/>
          </button>

          <Link to="/active" className="gn-secondary">
            Back to journey
          </Link>
        </section>
      </main>
    );
  }

  const profile = journey.passenger_profile;
  const avoid = profile.avoid_stairs || profile.mobility === 'WHEELCHAIR';

  return (
    <GuidedNavigation
      key={`${journey.journey_id}-${inbound}-${avoid}`}
      journey={journey}
      from={inbound}
      destination={outbound}
      initialAvoidStairs={avoid}
    />
  );
}

export function StationMapPage() {
  const { journeyId, profile } = useJourney();

  return journeyId
    ? <LinkedNavigation key={journeyId} id={journeyId}/>
    : <GuidedNavigation
        from="2"
        destination="7"
        initialAvoidStairs={
          profile.avoidStairs || profile.mobility === 'WHEELCHAIR'
        }
      />;
}
