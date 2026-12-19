export type DataMode = 'LIVE' | 'CACHED' | 'TIMETABLE' | 'REPLAY';
export type Freshness = 'FRESH' | 'STALE' | 'UNKNOWN';
export type RiskLevel = 'NORMAL' | 'CAUTION' | 'HIGH_RISK' | 'LIKELY_INFEASIBLE' | 'UNKNOWN';
export type Mobility = 'STANDARD' | 'SLOW_WALKING' | 'WHEELCHAIR';
export type Luggage = 'NONE' | 'LIGHT' | 'HEAVY';
export type Familiarity = 'FAMILIAR' | 'FIRST_VISIT';

export interface PassengerProfile {
  mobility: Mobility;
  luggage: Luggage;
  stationFamiliarity: Familiarity;
  partySize: number;
  avoidStairs: boolean;
}

export interface StationPoint {
  code: string;
  name: string;
  lat: number;
  lng: number;
  km: number;
  scheduledArr?: string;
  scheduledDep?: string;
  platform?: string;
}

export interface TrainLeg {
  trainNumber: string;
  trainName: string;
  originStartDate: string;
  fromStation: string;
  fromName: string;
  toStation: string;
  toName: string;
  scheduledDeparture: string;
  scheduledArrival: string;
  expectedDeparture: string;
  expectedArrival: string;
  delayMinutes: number;
  platform: string;
  coach: string;
  status: 'RUNNING' | 'SCHEDULED' | 'ARRIVED' | 'DEPARTED';
  provenance: 'OBSERVED' | 'PREDICTED' | 'SCHEDULED';
  freshness: Freshness;
  source: string;
  routePoints: StationPoint[];
}

export interface JourneyCandidate {
  id: string;
  connectionStation: string;
  connectionName: string;
  inbound: TrainLeg;
  outbound: TrainLeg;
  guidedTransferSec: number;
  unguidedTransferSec: number;
  accessibleTransferSec: number;
  ticketAvailability: 'UNKNOWN' | 'CHECK_IRCTC';
  dataMode: DataMode;
  destinationArrival: string;
  tags: string[];
}

export interface SavedJourney {
  id: string;
  status: 'ACTIVE' | 'UPCOMING' | 'COMPLETED';
  dateLabel: string;
  fromLabel: string;
  toLabel: string;
  connectionStation: string;
  inboundTrain: string;
  outboundTrain: string;
  inboundDelayMin: number;
  risk: RiskLevel;
  bufferMin: number;
  note: string;
}

export interface RescueOption {
  id: string;
  kind: 'NAVIGATION' | 'PORTER' | 'ALTERNATIVE_SERVICE';
  title: string;
  subtitle: string;
  trainNumber?: string;
  trainName?: string;
  departure?: string;
  arrival?: string;
  platform?: string;
  transferSec: number;
  bufferSec: number;
  feasibility: 'FEASIBLE' | 'UNCERTAIN' | 'INFEASIBLE' | 'UNAVAILABLE';
  availability: 'NOT_REQUIRED' | 'CONFIRMED' | 'UNKNOWN' | 'UNAVAILABLE';
  reason: string;
  deadlineLabel?: string;
}

export interface CoachInfo {
  code: string;
  type: 'ENG' | 'AC' | 'SL' | 'GEN' | 'PANTRY' | 'SLR';
  positionMeters: number; // distance from west end (0m) of 550m platform
}

export const KYN_COACHES: CoachInfo[] = [
  { code: 'ENG', type: 'ENG', positionMeters: 22 },
  { code: 'SLR', type: 'SLR', positionMeters: 52 },
  { code: 'GEN1', type: 'GEN', positionMeters: 86 },
  { code: 'A1', type: 'AC', positionMeters: 126 },
  { code: 'A2', type: 'AC', positionMeters: 164 },
  { code: 'B1', type: 'AC', positionMeters: 202 },
  { code: 'B2', type: 'AC', positionMeters: 240 },
  { code: 'B3', type: 'AC', positionMeters: 278 },
  { code: 'PC', type: 'PANTRY', positionMeters: 316 },
  { code: 'S1', type: 'SL', positionMeters: 354 },
  { code: 'S2', type: 'SL', positionMeters: 392 },
  { code: 'S3', type: 'SL', positionMeters: 430 },
  { code: 'S4', type: 'SL', positionMeters: 468 },
  { code: 'GEN2', type: 'GEN', positionMeters: 506 },
  { code: 'SLR2', type: 'SLR', positionMeters: 540 },
];

export interface PlatformSpec {
  id: string;
  label: string;
  lengthM: number;
  widthM: number;
  trackGapLeftM: number;
  trackGapRightM: number;
  verticalGapCm: number;
  zIndex: number; // visual cross-track order
  tracksBefore: number;
}

// Derived from real OpenStreetMap extract in data/processed/station_KYN_graph.json
export const KYN_PLATFORMS: PlatformSpec[] = [
  { id: '1A', label: 'PF 1 / 1A', lengthM: 552, widthM: 8.4, trackGapLeftM: 0, trackGapRightM: 4.8, verticalGapCm: 18, zIndex: 0, tracksBefore: 0 },
  { id: '2', label: 'PF 2 / 3', lengthM: 370, widthM: 10.6, trackGapLeftM: 4.8, trackGapRightM: 9.2, verticalGapCm: 16, zIndex: 1, tracksBefore: 2 },
  { id: '4', label: 'PF 4 / 5', lengthM: 568, widthM: 11.4, trackGapLeftM: 9.2, trackGapRightM: 9.4, verticalGapCm: 15, zIndex: 2, tracksBefore: 2 },
  { id: '7', label: 'PF 6 / 7', lengthM: 585, widthM: 11.0, trackGapLeftM: 9.4, trackGapRightM: 0, verticalGapCm: 17, zIndex: 3, tracksBefore: 2 },
];

export const KYN_PLATFORM_POLYGONS: { ref: string; coords: [number, number][] }[] = [
  { ref: 'PF 1', coords: [[19.23579, 73.13105], [19.23592, 73.13100], [19.23433, 73.12684], [19.23427, 73.12687]] },
  { ref: 'PF 2 / 3', coords: [[19.23519, 73.13014], [19.23629, 73.13318], [19.23635, 73.13316], [19.23524, 73.13010]] },
  { ref: 'PF 4 / 5', coords: [[19.23403, 73.12738], [19.23574, 73.13247], [19.23585, 73.13244], [19.23426, 73.12800]] },
  { ref: 'PF 6 / 7', coords: [[19.23425, 73.12844], [19.23605, 73.13367], [19.23607, 73.13366], [19.23441, 73.12897]] },
];

// Real GPS coordinates along Indian Railways Central Line & approaches
export const CORRIDOR_MALWA: StationPoint[] = [
  { code: 'BSL', name: 'Bhusaval Jn', lat: 21.0434, lng: 75.7867, km: 0, scheduledDep: '04:05', platform: '4' },
  { code: 'MMR', name: 'Manmad Jn', lat: 20.2554, lng: 74.4396, km: 184, scheduledArr: '06:42', scheduledDep: '06:47', platform: '2' },
  { code: 'NK', name: 'Nashik Road', lat: 19.9461, lng: 73.8414, km: 257, scheduledArr: '07:50', scheduledDep: '07:55', platform: '1' },
  { code: 'IGP', name: 'Igatpuri', lat: 19.6968, lng: 73.5624, km: 308, scheduledArr: '08:48', scheduledDep: '08:53', platform: '2' },
  { code: 'KSRA', name: 'Kasara', lat: 19.6476, lng: 73.4743, km: 322, scheduledArr: '09:18', scheduledDep: '09:20', platform: '1' },
  { code: 'TLA', name: 'Titwala', lat: 19.2952, lng: 73.2044, km: 381, scheduledArr: '09:50', scheduledDep: '09:51', platform: '2' },
  { code: 'KYN', name: 'Kalyan Jn', lat: 19.2355, lng: 73.1304, km: 392, scheduledArr: '10:00', scheduledDep: '10:05', platform: '2' },
  { code: 'TNA', name: 'Thane', lat: 19.1860, lng: 72.9759, km: 412, scheduledArr: '10:25', scheduledDep: '10:27', platform: '5' },
  { code: 'DR', name: 'Dadar Central', lat: 19.0178, lng: 72.8432, km: 437, scheduledArr: '10:52', scheduledDep: '10:55', platform: '11' },
  { code: 'CSMT', name: 'Mumbai CSMT', lat: 18.9398, lng: 72.8355, km: 446, scheduledArr: '11:15', platform: '14' },
];

export const CORRIDOR_OUTBOUND_PUNE: StationPoint[] = [
  { code: 'CSMT', name: 'Mumbai CSMT', lat: 18.9398, lng: 72.8355, km: 0, scheduledDep: '09:50', platform: '12' },
  { code: 'DR', name: 'Dadar Central', lat: 19.0178, lng: 72.8432, km: 9, scheduledArr: '10:02', scheduledDep: '10:04', platform: '10' },
  { code: 'TNA', name: 'Thane', lat: 19.1860, lng: 72.9759, km: 34, scheduledArr: '10:22', scheduledDep: '10:24', platform: '6' },
  { code: 'KYN', name: 'Kalyan Jn', lat: 19.2355, lng: 73.1304, km: 54, scheduledArr: '10:40', scheduledDep: '10:45', platform: '7' },
  { code: 'KJT', name: 'Karjat', lat: 18.9102, lng: 73.3283, km: 100, scheduledArr: '11:28', scheduledDep: '11:30', platform: '2' },
  { code: 'LNL', name: 'Lonavala', lat: 18.7495, lng: 73.4090, km: 128, scheduledArr: '12:12', scheduledDep: '12:15', platform: '2' },
  { code: 'PUNE', name: 'Pune Jn', lat: 18.5289, lng: 73.8744, km: 192, scheduledArr: '13:20', platform: '3' },
];

export const CORRIDOR_ALT_KONARK: StationPoint[] = [
  { code: 'KYN', name: 'Kalyan Jn', lat: 19.2355, lng: 73.1304, km: 0, scheduledDep: '11:20', platform: '4' },
  { code: 'KJT', name: 'Karjat', lat: 18.9102, lng: 73.3283, km: 46, scheduledArr: '12:04', scheduledDep: '12:06', platform: '1' },
  { code: 'LNL', name: 'Lonavala', lat: 18.7495, lng: 73.4090, km: 74, scheduledArr: '12:48', scheduledDep: '12:50', platform: '1' },
  { code: 'PUNE', name: 'Pune Jn', lat: 18.5289, lng: 73.8744, km: 138, scheduledArr: '13:55', platform: '2' },
];

export const JOURNEY_CANDIDATES: JourneyCandidate[] = [
  {
    id: 'cand_kyn_01',
    connectionStation: 'KYN',
    connectionName: 'Kalyan Junction',
    inbound: {
      trainNumber: '12919',
      trainName: 'Malwa SF Express',
      originStartDate: '2026-12-18',
      fromStation: 'NK',
      fromName: 'Nashik Road',
      toStation: 'KYN',
      toName: 'Kalyan Jn',
      scheduledDeparture: '07:55',
      scheduledArrival: '10:00',
      expectedDeparture: '08:28',
      expectedArrival: '10:33',
      delayMinutes: 33,
      platform: '2',
      coach: 'B2',
      status: 'RUNNING',
      provenance: 'PREDICTED',
      freshness: 'FRESH',
      source: 'SCENARIO_FIXTURE',
      routePoints: CORRIDOR_MALWA,
    },
    outbound: {
      trainNumber: '12101',
      trainName: 'Jnaneswari SF Express',
      originStartDate: '2026-12-19',
      fromStation: 'KYN',
      fromName: 'Kalyan Jn',
      toStation: 'PUNE',
      toName: 'Pune Jn',
      scheduledDeparture: '10:45',
      scheduledArrival: '13:20',
      expectedDeparture: '10:45',
      expectedArrival: '13:20',
      delayMinutes: 0,
      platform: '7',
      coach: 'B3',
      status: 'RUNNING',
      provenance: 'PREDICTED',
      freshness: 'FRESH',
      source: 'SCENARIO_FIXTURE',
      routePoints: CORRIDOR_OUTBOUND_PUNE,
    },
    guidedTransferSec: 660,
    unguidedTransferSec: 960,
    accessibleTransferSec: 780,
    ticketAvailability: 'CHECK_IRCTC',
    dataMode: 'REPLAY',
    destinationArrival: '13:20',
    tags: ['Primary demo', 'KYN 3D ready', 'Replay'],
  },
  {
    id: 'cand_kyn_02',
    connectionStation: 'KYN',
    connectionName: 'Kalyan Junction',
    inbound: {
      trainNumber: '12919',
      trainName: 'Malwa SF Express',
      originStartDate: '2026-12-18',
      fromStation: 'NK',
      fromName: 'Nashik Road',
      toStation: 'KYN',
      toName: 'Kalyan Jn',
      scheduledDeparture: '07:55',
      scheduledArrival: '10:00',
      expectedDeparture: '08:28',
      expectedArrival: '10:33',
      delayMinutes: 33,
      platform: '2',
      coach: 'B2',
      status: 'RUNNING',
      provenance: 'PREDICTED',
      freshness: 'FRESH',
      source: 'SCENARIO_FIXTURE',
      routePoints: CORRIDOR_MALWA,
    },
    outbound: {
      trainNumber: '11019',
      trainName: 'Konark Express',
      originStartDate: '2026-12-19',
      fromStation: 'KYN',
      fromName: 'Kalyan Jn',
      toStation: 'PUNE',
      toName: 'Pune Jn',
      scheduledDeparture: '11:20',
      scheduledArrival: '13:55',
      expectedDeparture: '11:20',
      expectedArrival: '13:55',
      delayMinutes: 0,
      platform: '4',
      coach: 'A1',
      status: 'SCHEDULED',
      provenance: 'SCHEDULED',
      freshness: 'FRESH',
      source: 'TIMETABLE',
      routePoints: CORRIDOR_ALT_KONARK,
    },
    guidedTransferSec: 540,
    unguidedTransferSec: 780,
    accessibleTransferSec: 660,
    ticketAvailability: 'CHECK_IRCTC',
    dataMode: 'TIMETABLE',
    destinationArrival: '13:55',
    tags: ['Safest buffer', 'Step-free ready'],
  },
  {
    id: 'cand_kyn_03',
    connectionStation: 'KYN',
    connectionName: 'Kalyan Junction',
    inbound: {
      trainNumber: '12138',
      trainName: 'Punjab Mail',
      originStartDate: '2026-12-18',
      fromStation: 'NK',
      fromName: 'Nashik Road',
      toStation: 'KYN',
      toName: 'Kalyan Jn',
      scheduledDeparture: '08:15',
      scheduledArrival: '10:15',
      expectedDeparture: '08:25',
      expectedArrival: '10:25',
      delayMinutes: 10,
      platform: '4',
      coach: 'A2',
      status: 'RUNNING',
      provenance: 'OBSERVED',
      freshness: 'FRESH',
      source: 'TIMETABLE',
      routePoints: CORRIDOR_MALWA,
    },
    outbound: {
      trainNumber: '12123',
      trainName: 'Deccan Queen SF',
      originStartDate: '2026-12-19',
      fromStation: 'KYN',
      fromName: 'Kalyan Jn',
      toStation: 'PUNE',
      toName: 'Pune Jn',
      scheduledDeparture: '11:05',
      scheduledArrival: '13:35',
      expectedDeparture: '11:05',
      expectedArrival: '13:35',
      delayMinutes: 0,
      platform: '5',
      coach: 'B1',
      status: 'SCHEDULED',
      provenance: 'SCHEDULED',
      freshness: 'FRESH',
      source: 'TIMETABLE',
      routePoints: CORRIDOR_ALT_KONARK,
    },
    guidedTransferSec: 420,
    unguidedTransferSec: 600,
    accessibleTransferSec: 540,
    ticketAvailability: 'CHECK_IRCTC',
    dataMode: 'TIMETABLE',
    destinationArrival: '13:35',
    tags: ['Same island PF 4/5', 'Fastest arrival'],
  },
];

export const INITIAL_SAVED_JOURNEYS: SavedJourney[] = [
  {
    id: 'j_past_01',
    status: 'COMPLETED',
    dateLabel: '12 Dec 2026',
    fromLabel: 'Nashik Road (NK)',
    toLabel: 'Pune Jn (PUNE)',
    connectionStation: 'KYN',
    inboundTrain: '12919 Malwa SF',
    outboundTrain: '12127 Intercity SF',
    inboundDelayMin: 14,
    risk: 'NORMAL',
    bufferMin: 19,
    note: 'Transferred smoothly via West FOB from PF 2 to PF 4 in 8m 40s.',
  },
  {
    id: 'j_past_02',
    status: 'COMPLETED',
    dateLabel: '03 Dec 2026',
    fromLabel: 'New Delhi (NDLS)',
    toLabel: 'Howrah (HWH)',
    connectionStation: 'CNB',
    inboundTrain: '12302 Howrah Rajdhani',
    outboundTrain: '12314 Sealdah Rajdhani',
    inboundDelayMin: 42,
    risk: 'HIGH_RISK',
    bufferMin: -4,
    note: 'Switched early to Plan B (12304 Poorva Express) before reaching CNB.',
  },
  {
    id: 'j_up_01',
    status: 'UPCOMING',
    dateLabel: '24 Dec 2026',
    fromLabel: 'Mumbai CSMT',
    toLabel: 'New Delhi (NDLS)',
    connectionStation: 'KYN',
    inboundTrain: '12105 Vidarbha SF',
    outboundTrain: '12951 Rajdhani SF',
    inboundDelayMin: 0,
    risk: 'NORMAL',
    bufferMin: 38,
    note: 'Monitoring activates 3 hours before scheduled departure.',
  },
];

export function computeTransferEstimate(
  fromPlatformId: string,
  toPlatformId: string,
  fromCoachCode: string,
  toCoachCode: string,
  profile: PassengerProfile,
): {
  walkDistanceM: number;
  crossDistanceM: number;
  alongDistanceM: number;
  alightSec: number;
  walkSec: number;
  bridgeSec: number;
  boardingSec: number;
  totalSec: number;
  guidedTotalSec: number;
  unguidedTotalSec: number;
  usesLift: boolean;
  fobName: string;
} {
  const fromPf = KYN_PLATFORMS.find((p) => p.id === fromPlatformId) ?? KYN_PLATFORMS[1];
  const toPf = KYN_PLATFORMS.find((p) => p.id === toPlatformId) ?? KYN_PLATFORMS[3];
  const fromCoach = KYN_COACHES.find((c) => c.code === fromCoachCode) ?? KYN_COACHES[6];
  const toCoach = KYN_COACHES.find((c) => c.code === toCoachCode) ?? KYN_COACHES[7];

  const sameIsland = fromPf.id === toPf.id;
  // Two real-scale FOB positions along the 585m Kalyan corridor: West FOB at 155m, Central FOB at 330m
  const westFobX = 155;
  const centralFobX = 330;
  const distViaWest = Math.abs(fromCoach.positionMeters - westFobX) + Math.abs(toCoach.positionMeters - westFobX);
  const distViaCentral = Math.abs(fromCoach.positionMeters - centralFobX) + Math.abs(toCoach.positionMeters - centralFobX);
  const useCentral = distViaCentral <= distViaWest;
  const fobName = sameIsland ? 'Same Island (Direct walk)' : useCentral ? 'Central FOB (330m mark)' : 'West FOB (155m mark)';

  const alongDistanceM = sameIsland
    ? Math.abs(fromCoach.positionMeters - toCoach.positionMeters)
    : Math.min(distViaWest, distViaCentral);

  const crossDistanceM = sameIsland ? 0 : Math.abs(fromPf.zIndex - toPf.zIndex) * 24 + 8;
  const walkDistanceM = Math.round(alongDistanceM + crossDistanceM);

  const usesLift = profile.avoidStairs || profile.mobility === 'WHEELCHAIR';
  const baseSpeed = profile.mobility === 'WHEELCHAIR' ? 0.68 : profile.mobility === 'SLOW_WALKING' ? 0.78 : 1.05;
  const luggagePenalty = profile.luggage === 'HEAVY' ? 0.82 : profile.luggage === 'LIGHT' ? 0.93 : 1.0;
  const speed = baseSpeed * luggagePenalty;

  const alightSec = profile.mobility === 'WHEELCHAIR' ? 120 : profile.luggage === 'HEAVY' ? 85 : 60;
  const walkSec = Math.round(walkDistanceM / speed);
  const bridgeSec = sameIsland ? 0 : usesLift ? 150 : 95;
  const familiaritySec = profile.stationFamiliarity === 'FIRST_VISIT' ? 75 : 20;
  const boardingSec = 110 + (profile.partySize > 2 ? 35 : 0);

  const guidedTotalSec = alightSec + walkSec + bridgeSec + boardingSec + Math.round(familiaritySec * 0.4);
  const unguidedTotalSec = guidedTotalSec + Math.round(familiaritySec * 1.6) + 140;

  return {
    walkDistanceM,
    crossDistanceM,
    alongDistanceM: Math.round(alongDistanceM),
    alightSec,
    walkSec,
    bridgeSec,
    boardingSec,
    totalSec: guidedTotalSec,
    guidedTotalSec,
    unguidedTotalSec,
    usesLift,
    fobName,
  };
}

export function classifyRisk(bufferSec: number): {
  level: RiskLevel;
  label: string;
  color: string;
  bg: string;
} {
  if (bufferSec < -60) return { level: 'LIKELY_INFEASIBLE', label: 'Likely Infeasible', color: '#a82c2c', bg: '#fceaea' };
  if (bufferSec <= 180) return { level: 'HIGH_RISK', label: 'High Risk', color: '#b44816', bg: '#fff1e6' };
  if (bufferSec <= 480) return { level: 'CAUTION', label: 'Caution', color: '#8f6212', bg: '#fff8e3' };
  return { level: 'NORMAL', label: 'Safe Buffer', color: '#145c46', bg: '#e6f3ec' };
}

export function formatDuration(seconds: number): string {
  const neg = seconds < 0;
  const abs = Math.abs(Math.round(seconds));
  const m = Math.floor(abs / 60);
  const s = abs % 60;
  const core = s === 0 ? `${m}m` : `${m}m ${String(s).padStart(2, '0')}s`;
  return neg ? `−${core}` : core;
}

export function addMinutesHHMM(hhmm: string, mins: number): string {
  const [h, m] = hhmm.split(':').map(Number);
  const total = ((h * 60 + m + Math.round(mins)) % 1440 + 1440) % 1440;
  return `${String(Math.floor(total / 60)).padStart(2, '0')}:${String(total % 60).padStart(2, '0')}`;
}