export type DataMode = 'LIVE' | 'CACHED' | 'REPLAY';
export type ConnectionRisk = 'NORMAL' | 'CAUTION' | 'HIGH_RISK' | 'LIKELY_INFEASIBLE' | 'UNKNOWN';

export interface PassengerProfileRequest {
  mobility: 'STANDARD' | 'SLOW_WALKING' | 'WHEELCHAIR';
  luggage: 'NONE' | 'LIGHT' | 'HEAVY';
  station_familiarity: 'FAMILIAR' | 'FIRST_VISIT' | 'UNKNOWN';
  party_size: number;
  avoid_stairs: boolean;
}

export interface JourneyLeg {
  train_number: string;
  origin_start_date: string;
  from_station: string;
  to_station: string;
  from_stop_sequence?: number | null;
  to_stop_sequence?: number | null;
  coach?: string | null;
  scheduled_departure: string;
  scheduled_arrival: string;
  interchange_snapshot?: Record<string, unknown> | null;
}

export interface JourneyAssessment {
  assessment_id: string;
  evaluated_at: string;
  method: string;
  risk_level: ConnectionRisk;
  miss_probability: number | null;
  evidence_quality: string;
  available_seconds: number | null;
  buffer_seconds: number | null;
  buffer_range_seconds: { min: number; max: number } | null;
  latest_feasible_arrival: string | null;
  transfer: { estimate_seconds: number | null; min_seconds: number | null; max_seconds: number | null; basis: string };
  recommended_action: string;
  reasons: Array<{ code: string; message: string }>;
}

export interface JourneySearchCandidate {
  legs: [JourneyLeg, JourneyLeg];
  connection_station: string;
  assessment: JourneyAssessment;
  destination_arrival: string;
  ticket_availability: 'UNKNOWN';
}

export interface JourneySearchResponse {
  items: JourneySearchCandidate[];
  data_mode: DataMode;
  source?: string;
  disclaimer?: string;
}

export interface JourneyResponse {
  journey_id: string;
  version: number;
  status: 'ACTIVE' | 'COMPLETED' | 'CANCELLED';
  data_mode: DataMode;
  connection_station: string;
  legs: [JourneyLeg, JourneyLeg];
  passenger_profile: PassengerProfileRequest;
  assessment: JourneyAssessment;
  created_at: string;
  updated_at: string;
  latest_alert?: { message: string; risk_level: ConnectionRisk } | null;
}

export interface RescueResponse {
  journey_version: number;
  data_mode: DataMode;
  risk_level: ConnectionRisk;
  options: Array<Record<string, unknown> & { option_id: string; kind?: string }>;
}
