import {
  clearOfflineJourney,
  saveOfflineJourney,
} from '../utils/offlineJourney';
import { createContext, useCallback, ReactNode, useContext, useRef, useState } from 'react';
import type {
  JourneyResponse,
  JourneySearchCandidate,
  PassengerProfileRequest,
} from '../api/types';
import { rememberJourney } from '../utils/journeyHistory';
import { createJourney } from '../api/client';
const ACTIVE_JOURNEY_KEY = 'fogmode.active-journey-id.v1';

interface PassengerProfile {
  mobility: PassengerProfileRequest['mobility'];
  luggage: PassengerProfileRequest['luggage'];
  stationFamiliarity: PassengerProfileRequest['station_familiarity'];
  partySize: number;
  avoidStairs: boolean;
}

interface JourneyContextValue {
  profile: PassengerProfile;
  setProfile: (profile: PassengerProfile) => void;
  inboundCoach: string;
  setInboundCoach: (coach: string) => void;
  outboundCoach: string;
  setOutboundCoach: (coach: string) => void;
  searchResults: JourneySearchCandidate[];
  setSearchResults: (items: JourneySearchCandidate[]) => void;
  selectedSearchCandidate: JourneySearchCandidate | null;
  selectedCreationMode: 'TIMETABLE' | 'REPLAY' | null;
  selectSearchCandidate: (
    item: JourneySearchCandidate,
    mode: 'TIMETABLE' | 'REPLAY',
  ) => void;
  activeJourney: JourneyResponse | null;
  setActiveJourney: (journey: JourneyResponse | null) => void;
  journeyId: string | null;
  createTrackedJourney: () => Promise<JourneyResponse>;
}

const JourneyContext = createContext<JourneyContextValue | null>(null);

export function JourneyProvider({ children }: { children: ReactNode }) {
  const [profile, setProfile] = useState<PassengerProfile>({
    mobility: 'STANDARD',
    luggage: 'HEAVY',
    stationFamiliarity: 'FIRST_VISIT',
    partySize: 1,
    avoidStairs: false,
  });
  const [inboundCoach, setInboundCoach] = useState('');
  const [outboundCoach, setOutboundCoach] = useState('');
  const [searchResults, setSearchResults] = useState<JourneySearchCandidate[]>([]);
  const [selectedSearchCandidate, setSelectedSearchCandidate] = useState<JourneySearchCandidate | null>(null);
  const [selectedCreationMode, setSelectedCreationMode] =
    useState<'TIMETABLE' | 'REPLAY' | null>(null);

  const creationAttempt = useRef<{
    payload: string;
    key: `${string}-${string}-${string}-${string}-${string}`;
  } | null>(null);

  const [activeJourney, setActiveJourneyState] = useState<JourneyResponse | null>(null);
  const [journeyId, setJourneyId] = useState<string | null>(() => localStorage.getItem(ACTIVE_JOURNEY_KEY));

  const setActiveJourney = useCallback(
    (journey: JourneyResponse | null) => {
      setActiveJourneyState((previous) => {
        if (
          previous &&
          journey &&
          previous.journey_id === journey.journey_id &&
          previous.version > journey.version
        ) {
          return previous;
        }

        return journey;
      });

      setJourneyId(journey?.journey_id ?? null);

      if (journey) {
        rememberJourney(journey.journey_id);
        localStorage.setItem(
          ACTIVE_JOURNEY_KEY,
          journey.journey_id,
        );
        void saveOfflineJourney(journey);
      } else {
        localStorage.removeItem(ACTIVE_JOURNEY_KEY);
        clearOfflineJourney();
      }
    },
    [],
  );

  const selectSearchCandidate = (
    item: JourneySearchCandidate,
    mode: 'TIMETABLE' | 'REPLAY',
  ) => {
    setSelectedSearchCandidate(item);
    setSelectedCreationMode(mode);
    creationAttempt.current = null;

    if (mode === 'REPLAY') {
      setProfile({
        mobility: 'STANDARD',
        luggage: 'HEAVY',
        stationFamiliarity: 'FIRST_VISIT',
        partySize: 1,
        avoidStairs: false,
      });

      setInboundCoach('B2');
      setOutboundCoach('B3');
    } else {
      setInboundCoach(item.legs[0].coach ?? '');
      setOutboundCoach(item.legs[1].coach ?? '');
    }
  };

  const createTrackedJourney = async () => {
    const selected = selectedSearchCandidate;
    const mode = selectedCreationMode;

    if (!selected || !mode) {
      throw new Error('Select a connection first.');
    }

    const [inbound, outbound] = selected.legs;

    const cleanCoach = (value: string) => {
      const coach = value.trim();

      return coach && coach !== '—'
        ? coach
        : null;
    };

    const payload: Parameters<typeof createJourney>[0] = {
      legs: [
        {
          train_number: inbound.train_number,
          origin_start_date: inbound.origin_start_date,
          from_station: inbound.from_station,
          to_station: inbound.to_station,
          from_stop_sequence:
            mode === 'TIMETABLE'
              ? inbound.from_stop_sequence
              : undefined,
          to_stop_sequence:
            mode === 'TIMETABLE'
              ? inbound.to_stop_sequence
              : undefined,
          coach: cleanCoach(inboundCoach),
        },
        {
          train_number: outbound.train_number,
          origin_start_date: outbound.origin_start_date,
          from_station: outbound.from_station,
          to_station: outbound.to_station,
          from_stop_sequence:
            mode === 'TIMETABLE'
              ? outbound.from_stop_sequence
              : undefined,
          to_stop_sequence:
            mode === 'TIMETABLE'
              ? outbound.to_stop_sequence
              : undefined,
          coach: cleanCoach(outboundCoach),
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

      data_mode: mode,
    };

    const serialized = JSON.stringify(payload);

    if (
      !creationAttempt.current ||
      creationAttempt.current.payload !== serialized
    ) {
      creationAttempt.current = {
        payload: serialized,
        key: crypto.randomUUID(),
      };
    }

    const journey = await createJourney(
      payload,
      creationAttempt.current.key,
    );

    setActiveJourney(journey);

    return journey;
  };

  return (
    <JourneyContext.Provider
      value={{
        profile, setProfile,
        inboundCoach, setInboundCoach,
        outboundCoach, setOutboundCoach,
        searchResults, setSearchResults, selectedSearchCandidate, selectedCreationMode, selectSearchCandidate,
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
