import { createContext, ReactNode, useContext, useMemo, useState } from 'react';
import {
  INITIAL_SAVED_JOURNEYS,
  JOURNEY_CANDIDATES,
  JourneyCandidate,
  PassengerProfile,
  SavedJourney,
  computeTransferEstimate,
} from '../data/fogmodeData';

interface JourneyContextValue {
  candidate: JourneyCandidate;
  setCandidate: (c: JourneyCandidate) => void;
  profile: PassengerProfile;
  setProfile: (p: PassengerProfile) => void;
  inboundPlatform: string;
  setInboundPlatform: (pf: string) => void;
  outboundPlatform: string;
  setOutboundPlatform: (pf: string) => void;
  inboundCoach: string;
  setInboundCoach: (c: string) => void;
  outboundCoach: string;
  setOutboundCoach: (c: string) => void;
  inboundDelayMin: number;
  setInboundDelayMin: (d: number) => void;
  outboundDelayMin: number;
  setOutboundDelayMin: (d: number) => void;
  trainProgress: number;
  setTrainProgress: (p: number) => void;
  savedJourneys: SavedJourney[];
  switchToAlternative: (trainNumber: string, trainName: string, dep: string, arr: string, pf: string) => void;
  transfer: ReturnType<typeof computeTransferEstimate>;
  availableSec: number;
  bufferSec: number;
  bufferMinSec: number;
  bufferMaxSec: number;
}

const JourneyContext = createContext<JourneyContextValue | null>(null);

function hhmmToMin(t: string): number {
  const [h, m] = t.split(':').map(Number);
  return h * 60 + m;
}

export function JourneyProvider({ children }: { children: ReactNode }) {
  const [candidate, setCandidateState] = useState<JourneyCandidate>(JOURNEY_CANDIDATES[0]);
  const [profile, setProfile] = useState<PassengerProfile>({
    mobility: 'STANDARD',
    luggage: 'HEAVY',
    stationFamiliarity: 'FIRST_VISIT',
    partySize: 1,
    avoidStairs: false,
  });
  const [inboundPlatform, setInboundPlatform] = useState('2');
  const [outboundPlatform, setOutboundPlatform] = useState('7');
  const [inboundCoach, setInboundCoach] = useState('B2');
  const [outboundCoach, setOutboundCoach] = useState('B3');
  const [inboundDelayMin, setInboundDelayMin] = useState(33);
  const [outboundDelayMin, setOutboundDelayMin] = useState(0);
  const [trainProgress, setTrainProgress] = useState(0.56);
  const [savedJourneys, setSavedJourneys] = useState<SavedJourney[]>(INITIAL_SAVED_JOURNEYS);

  const setCandidate = (c: JourneyCandidate) => {
    setCandidateState(c);
    setInboundPlatform(c.inbound.platform);
    setOutboundPlatform(c.outbound.platform);
    setInboundCoach(c.inbound.coach);
    setOutboundCoach(c.outbound.coach);
    setInboundDelayMin(c.inbound.delayMinutes);
    setOutboundDelayMin(c.outbound.delayMinutes);
  };

  const transfer = useMemo(
    () => computeTransferEstimate(inboundPlatform, outboundPlatform, inboundCoach, outboundCoach, profile),
    [inboundPlatform, outboundPlatform, inboundCoach, outboundCoach, profile],
  );

  const availableSec = useMemo(() => {
    const arrMin = hhmmToMin(candidate.inbound.scheduledArrival) + inboundDelayMin;
    const depMin = hhmmToMin(candidate.outbound.scheduledDeparture) + outboundDelayMin;
    return (depMin - arrMin) * 60;
  }, [candidate, inboundDelayMin, outboundDelayMin]);

  const bufferSec = availableSec - transfer.guidedTotalSec;
  const bufferMinSec = availableSec - (transfer.guidedTotalSec + 180) - 300;
  const bufferMaxSec = availableSec - Math.max(180, transfer.guidedTotalSec - 120) + 180;

  const switchToAlternative = (trainNumber: string, trainName: string, dep: string, arr: string, pf: string) => {
    setCandidateState((prev) => ({
      ...prev,
      id: `switched_${trainNumber}`,
      destinationArrival: arr,
      outbound: {
        ...prev.outbound,
        trainNumber,
        trainName,
        scheduledDeparture: dep,
        expectedDeparture: dep,
        scheduledArrival: arr,
        expectedArrival: arr,
        delayMinutes: 0,
        platform: pf,
        status: 'SCHEDULED',
        provenance: 'SCHEDULED',
      },
    }));
    setOutboundPlatform(pf);
    setOutboundDelayMin(0);
    setSavedJourneys((prev) => [
      {
        id: `j_sw_${Date.now()}`,
        status: 'ACTIVE',
        dateLabel: 'Today · 19 Dec 2026',
        fromLabel: `${candidate.inbound.fromName} (${candidate.inbound.fromStation})`,
        toLabel: `${candidate.outbound.toName} (${candidate.outbound.toStation})`,
        connectionStation: candidate.connectionStation,
        inboundTrain: `${candidate.inbound.trainNumber} ${candidate.inbound.trainName}`,
        outboundTrain: `${trainNumber} ${trainName}`,
        inboundDelayMin,
        risk: 'NORMAL',
        bufferMin: Math.round((hhmmToMin(dep) - (hhmmToMin(candidate.inbound.scheduledArrival) + inboundDelayMin)) - transfer.guidedTotalSec / 60),
        note: `Switched monitoring to Plan B (${trainNumber} ${trainName}) on PF ${pf}.`,
      },
      ...prev.filter((j) => j.status !== 'ACTIVE'),
    ]);
  };

  return (
    <JourneyContext.Provider
      value={{
        candidate, setCandidate, profile, setProfile,
        inboundPlatform, setInboundPlatform, outboundPlatform, setOutboundPlatform,
        inboundCoach, setInboundCoach, outboundCoach, setOutboundCoach,
        inboundDelayMin, setInboundDelayMin, outboundDelayMin, setOutboundDelayMin,
        trainProgress, setTrainProgress, savedJourneys, switchToAlternative,
        transfer, availableSec, bufferSec, bufferMinSec, bufferMaxSec,
      }}
    >
      {children}
    </JourneyContext.Provider>
  );
}

export function useJourney() {
  const ctx = useContext(JourneyContext);
  if (!ctx) throw new Error('useJourney must be used inside JourneyProvider');
  return ctx;
}