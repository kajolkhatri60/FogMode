import { Route, Routes } from 'react-router-dom';
import { AppShell } from './components/layout/AppShell';
import { JourneyProvider } from './context/JourneyContext';
import { HomePage } from './pages/HomePage';
import { PlanJourneyPage } from './pages/PlanJourneyPage';
import { JourneySetupPage } from './pages/JourneySetupPage';
import { ActiveJourneyPage } from './pages/ActiveJourneyPage';
import { StationMapPage } from './pages/StationMapPage';
import { RescuePlanBPage } from './pages/RescuePlanBPage';
import { MyJourneysPage } from './pages/MyJourneysPage';
import { SharedJourneyPage } from './pages/SharedJourneyPage';
import { HelpPage } from './pages/HelpPage';
import { ComingSoonPage } from './pages/ComingSoonPage';

export default function App() {
  return (
    <JourneyProvider>
      <AppShell>
        <Routes>
          <Route path="/" element={<HomePage />} />
          <Route path="/plan" element={<PlanJourneyPage />} />
          <Route path="/setup" element={<JourneySetupPage />} />
          <Route path="/active" element={<ActiveJourneyPage />} />
          <Route path="/stations" element={<StationMapPage />} />
          <Route path="/rescue" element={<RescuePlanBPage />} />
          <Route path="/journeys" element={<MyJourneysPage />} />
          <Route path="/shared" element={<SharedJourneyPage />} />
          <Route path="/help" element={<HelpPage />} />
          <Route path="*" element={<ComingSoonPage title="Page not found" />} />
        </Routes>
      </AppShell>
    </JourneyProvider>
  );
}