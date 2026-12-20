import type {
  DataMode,
  JourneyResponse,
  JourneyCreationMode,
  JourneySearchResponse,
  PassengerProfileRequest,
  RescueResponse,
  TrainSearchResponse,
  NavigationResponse,
} from './types';

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL ?? '')
  .trim()
  .replace(/\/+$/, '')
  .replace(/\/v1$/, '');
const OWNER_TOKEN_KEY = 'fogmode.owner-token.v1';

export class ApiError extends Error {
  constructor(message: string, public readonly status: number, public readonly code?: string) {
    super(message);
    this.name = 'ApiError';
  }
}

function getOwnerToken(): string {
  let token = localStorage.getItem(OWNER_TOKEN_KEY);
  if (!token) {
    const bytes = crypto.getRandomValues(new Uint8Array(32));
    token = btoa(String.fromCharCode(...bytes)).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
    localStorage.setItem(OWNER_TOKEN_KEY, token);
  }
  return token;
}

export async function apiRequest<T>(path: string, init?: RequestInit): Promise<T> {
  if (!API_BASE_URL) throw new ApiError('Set VITE_API_BASE_URL in frontend/.env.local to connect FogMode to AWS.', 0);

  const headers = new Headers(init?.headers);
  headers.set('Accept', 'application/json');
  if (!headers.has('Authorization')) headers.set('Authorization', `Bearer ${getOwnerToken()}`);
  if (init?.body && !headers.has('Content-Type')) headers.set('Content-Type', 'application/json');

  const response = await fetch(`${API_BASE_URL}/v1${path}`, { ...init, headers });
  if (!response.ok) {
    let message = `FogMode API request failed (${response.status}).`;
    let code: string | undefined;
    try {
      const body = await response.json() as { message?: string; detail?: string; error?: { message?: string; code?: string } };
      message = body.error?.message ?? body.message ?? body.detail ?? message;
      code = body.error?.code;
    } catch {
      // Keep the status-based message if the server returns no JSON.
    }
    throw new ApiError(message, response.status, code);
  }

  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

function queryString(values: Record<string, string | number | boolean | undefined>): string {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(values)) {
    if (value !== undefined) params.set(key, String(value));
  }
  return params.toString();
}

export function searchJourneys(params: {
  from: string; to: string; date: string; profile: PassengerProfileRequest; dataMode?: DataMode; departureAfter?: string;
}): Promise<JourneySearchResponse> {
  const qs = queryString({
    from: params.from.trim().toUpperCase(),
    to: params.to.trim().toUpperCase(),
    date: params.date,
    departure_after: params.departureAfter,
    mobility: params.profile.mobility,
    luggage: params.profile.luggage,
    station_familiarity: params.profile.station_familiarity,
    party_size: params.profile.party_size,
    avoid_stairs: params.profile.avoid_stairs,
    data_mode: params.dataMode ?? 'CACHED',
  });
  return apiRequest(`/journeys/search?${qs}`);
}

export function searchBookedJourney(params: {
  from: string;
  to: string;
  connectionStation: string;
  date: string;
  outboundDate: string;
  inboundTrain: string;
  outboundTrain: string;
  profile: PassengerProfileRequest;
}): Promise<JourneySearchResponse & {
  search_type?: 'BOOKED';
}> {
  const qs = queryString({
    from: params.from,
    to: params.to,
    connection_station: params.connectionStation,
    date: params.date,
    outbound_date: params.outboundDate,
    inbound_train: params.inboundTrain,
    outbound_train: params.outboundTrain,
    mobility: params.profile.mobility,
    luggage: params.profile.luggage,
    station_familiarity: params.profile.station_familiarity,
    party_size: params.profile.party_size,
    avoid_stairs: params.profile.avoid_stairs,
    search_type: 'BOOKED',
    data_mode: 'CACHED',
  });

  return apiRequest(`/journeys/search?${qs}`);
}

export function searchTrains(params: { from: string; to: string; date: string; dataMode?: 'CACHED' | 'REPLAY'; departureAfter?: string }): Promise<TrainSearchResponse> {
  const qs = queryString({
    from: params.from.trim().toUpperCase(), to: params.to.trim().toUpperCase(),
    date: params.date,
    departure_after: params.departureAfter,
    data_mode: params.dataMode ?? 'CACHED',
  });
  return apiRequest(`/trains/search?${qs}`);
}

export function getReplayScenarios(): Promise<{ scenarios: string[]; data_mode: DataMode }> {
  return apiRequest('/replay/scenarios');
}

export function getReplayStep(scenario: string, step = 0): Promise<import('./types').ReplayStepResponse> {
  return apiRequest(`/replay/scenarios?${queryString({ scenario, step })}`);
}

export function createJourney(input: {
  legs: [Record<string, unknown>, Record<string, unknown>];
  connection_station: string;
  passenger_profile: PassengerProfileRequest;
  data_mode: JourneyCreationMode;
}, idempotencyKey = crypto.randomUUID()): Promise<JourneyResponse> {
  return apiRequest('/journeys', {
    method: 'POST',
    headers: { 'Idempotency-Key': idempotencyKey },
    body: JSON.stringify(input),
  });
}

export function getJourney(
  journeyId: string,
  signal?: AbortSignal,
  advanceReplay = false,
): Promise<JourneyResponse> {
  const query = advanceReplay
    ? '?advance_replay=true'
    : '';

  return apiRequest(
    `/journeys/${encodeURIComponent(journeyId)}${query}`,
    { signal, cache: 'no-store' },
  );
}

export function getRescuePlan(journeyId: string): Promise<RescueResponse> {
  return apiRequest(`/journeys/${encodeURIComponent(journeyId)}/rescue`);
}

export function switchJourney(journeyId: string, optionId: string, expectedVersion: number): Promise<JourneyResponse> {
  return apiRequest(`/journeys/${encodeURIComponent(journeyId)}/switch`, {
    method: 'POST',
    headers: { 'Idempotency-Key': crypto.randomUUID() },
    body: JSON.stringify({ option_id: optionId, expected_version: expectedVersion }),
  });
}

export function endJourney(journey: JourneyResponse, status: 'COMPLETED' | 'CANCELLED'): Promise<JourneyResponse> {
  return apiRequest(`/journeys/${encodeURIComponent(journey.journey_id)}`, {
    method: 'PATCH',
    body: JSON.stringify({ status, expected_version: journey.version }),
  });
}

export interface ShareCreated {
  share_id: string;
  share_token: string;
  expires_at: number;
  read_only: boolean;
}

export function createShare(journeyId: string, expiresInSeconds = 21600): Promise<ShareCreated> {
  return apiRequest(`/journeys/${encodeURIComponent(journeyId)}/share`, {
    method: 'POST',
    body: JSON.stringify({ expires_in_seconds: expiresInSeconds }),
  });
}

export function revokeShare(journeyId: string, shareId: string): Promise<void> {
  return apiRequest(`/journeys/${encodeURIComponent(journeyId)}/share/${encodeURIComponent(shareId)}`, { method: 'DELETE' });
}

export function getSharedJourney(shareToken: string): Promise<import('./types').SharedJourneyResponse> {
  return apiRequest('/shared/journey', { headers: { Authorization: `Bearer ${shareToken}` } });
}

export interface PorterBooking {
  booking_id: string;
  journey_id: string;
  status: string;
  mode: string;
  station: string;
  pickup_landmark: string | null;
  expires_at: number;
  simulation: boolean;
  disclaimer: string;
  demo_otp?: string;
  operator_token?: string;
  updated_at?: number;
  tracking_stage?: string;
  pickup_platform?: string | null;
  destination_platform?: string | null;
  pickup_coach?: string | null;
  destination_coach?: string | null;
  luggage?: string;
  party_size?: number;
  demo_charge_paise?: number | null;
  payment_collected?: boolean;
  completed_at?: number | null;
}

export function createPorterBooking(journeyId: string, optionId: string, expectedVersion: number): Promise<PorterBooking> {
  return apiRequest(`/journeys/${encodeURIComponent(journeyId)}/porter-bookings`, {
    method: 'POST', body: JSON.stringify({ option_id: optionId, expected_version: expectedVersion }),
  });
}

export function getPorterBooking(
  journeyId: string,
  bookingId: string,
): Promise<PorterBooking> {
  return apiRequest(
    `/journeys/${encodeURIComponent(journeyId)}/porter-bookings/${encodeURIComponent(bookingId)}`,
    {
      signal: AbortSignal.timeout(12000),
      cache: 'no-store',
    },
  );
}

export function verifyPorterBooking(journeyId: string, bookingId: string, otp: string): Promise<PorterBooking> {
  return apiRequest(`/journeys/${encodeURIComponent(journeyId)}/porter-bookings/${encodeURIComponent(bookingId)}/verify`, {
    method: 'POST', body: JSON.stringify({ otp }),
  });
}

export function updatePorterBooking(journeyId: string, bookingId: string, status: 'CANCELLED' | 'COMPLETED'): Promise<PorterBooking> {
  return apiRequest(`/journeys/${encodeURIComponent(journeyId)}/porter-bookings/${encodeURIComponent(bookingId)}`, {
    method: 'PATCH', body: JSON.stringify({ status }),
  });
}

export function submitPassengerFeedback(journeyId: string, feedback: {
  type: 'TRANSFER_TIME' | 'STATION_CONDITION';
  station_code: string;
  observed_at: string;
  duration_seconds?: number;
  condition?: 'CROWDED' | 'CLOSED' | 'LIFT_UNAVAILABLE';
}): Promise<{ report_id: string; status: string; used_for_calibration: boolean; message: string }> {
  return apiRequest(`/journeys/${encodeURIComponent(journeyId)}/feedback`, {
    method: 'POST', headers: { 'Idempotency-Key': crypto.randomUUID() }, body: JSON.stringify(feedback),
  });
}

export function getNavigationRoute(params: {
  station: string;
  from_platform: string;
  to_platform: string;
  avoid_stairs: boolean;
  journey_id?: string;
  start_node?: string;
}, signal?: AbortSignal): Promise<NavigationResponse> {
  const qs = queryString({ ...params, data_mode: 'REPLAY' });
  return apiRequest(`/navigation/route?${qs}`, {
    signal, cache: 'no-store',
  });
}


export function advancePorterReplay(
  journeyId: string,
  bookingId: string,
  operatorToken: string,
  action: 'arrive' | 'verify' | 'complete',
  otp?: string,
): Promise<PorterBooking> {
  const path =
    `/journeys/${encodeURIComponent(journeyId)}` +
    `/porter-bookings/${encodeURIComponent(bookingId)}`;

  return apiRequest(
    action === 'verify' ? `${path}/verify` : path,
    {
      method: action === 'verify' ? 'POST' : 'PATCH',
      headers: {
        Authorization: `Bearer ${operatorToken}`,
      },
      signal: AbortSignal.timeout(12000),
      body: JSON.stringify(
        action === 'verify'
          ? { otp }
          : {
              status: action === 'arrive'
                ? 'AT_PICKUP'
                : 'COMPLETED',
            },
      ),
    },
  );
}
