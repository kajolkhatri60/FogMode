import {
  lazy,
  Suspense,
  useEffect,
} from 'react';

import {
  Route,
  Routes,
  useLocation,
} from 'react-router-dom';

import { AppShell } from './components/layout/AppShell';

import {
  JourneyProvider,
  useJourney,
} from './context/JourneyContext';

import { rememberJourney } from './utils/journeyHistory';

const HomePage = lazy(() =>
  import('./pages/HomePage').then(
    (module) => ({ default: module.HomePage })
  )
);

const PlanJourneyPage = lazy(() =>
  import('./pages/PlanJourneyPage').then(
    (module) => ({ default: module.PlanJourneyPage })
  )
);

const JourneySetupPage = lazy(() =>
  import('./pages/JourneySetupPage').then(
    (module) => ({ default: module.JourneySetupPage })
  )
);

const ActiveJourneyPage = lazy(() =>
  import('./pages/ActiveJourneyPage').then(
    (module) => ({ default: module.ActiveJourneyPage })
  )
);

const StationMapPage = lazy(() =>
  import('./pages/StationMapPage').then(
    (module) => ({ default: module.StationMapPage })
  )
);

const RescuePlanBPage = lazy(() =>
  import('./pages/RescuePlanBPage').then(
    (module) => ({ default: module.RescuePlanBPage })
  )
);

const MyJourneysPage = lazy(() =>
  import('./pages/MyJourneysPage').then(
    (module) => ({ default: module.MyJourneysPage })
  )
);

const SharedJourneyPage = lazy(() =>
  import('./pages/SharedJourneyPage').then(
    (module) => ({ default: module.SharedJourneyPage })
  )
);

const SharedJourneyViewer = lazy(() =>
  import('./pages/SharedJourneyPage').then(
    (module) => ({ default: module.SharedJourneyViewer })
  )
);

const HelpPage = lazy(() =>
  import('./pages/HelpPage').then(
    (module) => ({ default: module.HelpPage })
  )
);

const ComingSoonPage = lazy(() =>
  import('./pages/ComingSoonPage').then(
    (module) => ({ default: module.ComingSoonPage })
  )
);

function JourneyHistoryRecorder() {
  const { journeyId } = useJourney();

  useEffect(() => {
    if (journeyId) rememberJourney(journeyId);
  }, [journeyId]);

  return null;
}

function PageLoading() {
  return (
    <div className="fm-page" role="status">
      <section className="fm-card">
        Loading FogMode…
      </section>
    </div>
  );
}

export default function App() {
  const location = useLocation();

  const isSharedViewer =
    location.pathname === '/shared'
    && new URLSearchParams(
      location.hash.slice(1)
    ).has('token');

  if (isSharedViewer) {
    return (
      <Suspense fallback={<PageLoading/>}>
        <SharedJourneyViewer/>
      </Suspense>
    );
  }

  return (
    <JourneyProvider>
      <JourneyHistoryRecorder/>

      <AppShell>
        <Suspense fallback={<PageLoading/>}>
          <Routes>
            <Route path="/" element={<HomePage/>}/>

            <Route path="/plan" element={<PlanJourneyPage/>}/>

            <Route path="/setup" element={<JourneySetupPage/>}/>

            <Route path="/active" element={<ActiveJourneyPage/>}/>

            <Route path="/stations" element={<StationMapPage/>}/>

            <Route path="/rescue" element={<RescuePlanBPage/>}/>

            <Route path="/journeys" element={<MyJourneysPage/>}/>

            <Route path="/shared" element={<SharedJourneyPage/>}/>

            <Route path="/help" element={<HelpPage/>}/>

            <Route
              path="*"
              element={<ComingSoonPage title="Page not found"/>}
            />
          </Routes>
        </Suspense>
      </AppShell>
    </JourneyProvider>
  );
}
