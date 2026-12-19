import { createContext, ReactNode, useContext, useMemo, useState } from 'react';
import {
  INITIAL_SAVED_JOURNEYS,
  JOURNEY_CANDIDATES,
  JourneyCandidate,
  PassengerProfile,
  SavedJourney,
  computeTransferEstimate,
} from '../data/fogmodeData';
import type { JourneyResponse, JourneySearchCandidate } from '../api/types';
import { createJourney } from '../api/client';

const ACTIVE_JOURNEY_KEY = 'fogmode.active-journey-id.v1';

function formatIstTime(value: string): string {
  return new Intl.DateTimeFormat('en-GB', { timeZone: 'Asia/Kolkata', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }).format(new Date(value));
}

export function mapSearchCandidate(item: JourneySearchCandidate): JourneyCandidate {
  const [inbound, outbound] = item.legs;
  const stop = (code: string) => ({ code, name: code, lat: 0, lng: 0, km: 0 });
  const leg = (value: typeof inbound) => ({
    trainNumber: value.train_number, trainName: `Train ${value.train_number}`, originStartDate: value.origin_start_date,
    fromStation: value.from_station, fromName: value.from_station, toStation: value.to_station, toName: value.to_station,
    scheduledDeparture: formatIstTime(value.scheduled_departure), scheduledArrival: formatIstTime(value.scheduled_arrival),
    expectedDeparture: formatIstTime(value.scheduled_departure), expectedArrival: formatIstTime(value.scheduled_arrival),
    delayMinutes: 0, platform: '—', coach: value.coach ?? '—', status: 'SCHEDULED' as const,
    provenance: 'SCHEDULED' as const, freshness: 'UNKNOWN' as const, source: 'BACKEND',
    routePoints: [stop(value.from_station), stop(item.connection_station), stop(value.to_station)],
  });
  const transfer = item.assessment.transfer.estimate_seconds ?? 0;
  return {
    id: `${inbound.train_number}-${outbound.train_number}-${inbound.origin_start_date}`,
    connectionStation: item.connection_station, connectionName: item.connection_station,
    inbound: leg(inbound), outbound: leg(outbound), guidedTransferSec: transfer,
    unguidedTransferSec: transfer, accessibleTransferSec: transfer,
    ticketAvailability: 'UNKNOWN', dataMode: 'REPLAY', destinationArrival: formatIstTime(item.destination_arrival),
    tags: [item.assessment.risk_level, item.assessment.evidence_quality],
  };
}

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
  searchResults: JourneySearchCandidate[];
  setSearchResults: (items: JourneySearchCandidate[]) => void;
  selectedSearchCandidate: JourneySearchCandidate | null;
  selectSearchCandidate: (item: JourneySearchCandidate) => void;
  activeJourney: JourneyResponse | null;
  setActiveJourney: (journey: JourneyResponse | null) => void;
  journeyId: string | null;
  createTrackedJourney: (item?: JourneySearchCandidate) => Promise<JourneyResponse>;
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
  const [searchResults, setSearchResults] = useState<JourneySearchCandidate[]>([]);
  const [selectedSearchCandidate, setSelectedSearchCandidate] = useState<JourneySearchCandidate | null>(null);
  const [activeJourney, setActiveJourneyState] = useState<JourneyResponse | null>(null);
  const [journeyId, setJourneyId] = useState<string | null>(() => localStorage.getItem(ACTIVE_JOURNEY_KEY));

  const setActiveJourney = (journey: JourneyResponse | null) => {
    setActiveJourneyState(journey);
    setJourneyId(journey?.journey_id ?? null);
    if (journey) localStorage.setItem(ACTIVE_JOURNEY_KEY, journey.journey_id);
    else localStorage.removeItem(ACTIVE_JOURNEY_KEY);
  };

  const selectSearchCandidate = (item: JourneySearchCandidate) => {
    setSelectedSearchCandidate(item);
    setCandidate(mapSearchCandidate(item));
  };

  const createTrackedJourney = async (item?: JourneySearchCandidate) => {
    const selected = item ?? selectedSearchCandidate;
    if (!selected) throw new Error('Search and select a backend connection first.');
    const [inbound, outbound] = selected.legs;
    const journey = await createJourney({
      legs: [
        {
          train_number: inbound.train_number,
          origin_start_date: inbound.origin_start_date,
          from_station: inbound.from_station,
          to_station: inbound.to_station,
          from_stop_sequence: inbound.from_stop_sequence,
          to_stop_sequence: inbound.to_stop_sequence,
          coach: inbound.coach ?? inboundCoach,
        },
        {
          train_number: outbound.train_number,
          origin_start_date: outbound.origin_start_date,
          from_station: outbound.from_station,
          to_station: outbound.to_station,
          from_stop_sequence: outbound.from_stop_sequence,
          to_stop_sequence: outbound.to_stop_sequence,
          coach: outbound.coach ?? outboundCoach,
        },
      ],
      connection_station: selected.connection_station,
      passenger_profile: {
        mobility: profile.mobility,
        luggage: profile.luggage,
        station_familiarity: profile.stationFamiliarity,
        party_size: profile.partySize,
        avoid_stairs: profile.avoidStairs,
      },
      data_mode: 'REPLAY',
    });
    setActiveJourney(journey);
    return journey;
  };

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
        searchResults, setSearchResults, selectedSearchCandidate, selectSearchCandidate,
        activeJourney, setActiveJourney, journeyId,
        createTrackedJourney,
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
