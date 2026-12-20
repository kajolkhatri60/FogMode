export type DataMode = 'LIVE' | 'CACHED' | 'REPLAY';
export type JourneyCreationMode = 'LIVE' | 'TIMETABLE' | 'REPLAY';
export type ConnectionRisk = 'NORMAL' | 'CAUTION' | 'HIGH_RISK' | 'LIKELY_INFEASIBLE' | 'UNKNOWN';

export interface PassengerProfileRequest {
  mobility: 'STANDARD' | 'SLOW_WALKING' | 'WHEELCHAIR';
  luggage: 'NONE' | 'LIGHT' | 'HEAVY';
  station_familiarity: 'FAMILIAR' | 'FIRST_VISIT' | 'UNKNOWN';
  party_size: number;
  avoid_stairs: boolean;
}

export interface TrainSnapshot {
  train_number: string;
  origin_start_date: string;
  station_code: string;
  stop_sequence: number | null;

  scheduled_arrival: string | null;
  scheduled_departure: string | null;

  expected_arrival: string | null;
  expected_departure: string | null;

  actual_arrival: string | null;
  actual_departure: string | null;

  platform: string | null;
  status: string;
  timing_provenance: string;
  platform_provenance: string;
  source: string;
  source_updated_at: string | null;
  fetched_at: string | null;
  freshness: 'FRESH' | 'STALE' | 'UNKNOWN';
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
  interchange_snapshot?: TrainSnapshot | null;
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
  conservative_latest_arrival: string | null;
  inbound_arrival: string | null;
  outbound_departure: string | null;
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

export interface TimetableMetadata {
  data_mode: DataMode;
  source?: string;
  disclaimer?: string;
  operating_days_verified?: boolean;
  ticket_availability_verified?: boolean;
}

export interface JourneySearchResponse
  extends TimetableMetadata {
  items: JourneySearchCandidate[];
  next_cursor?: string | null;
}

export interface TrainSearchResponse
  extends TimetableMetadata {
  items: JourneyLeg[];
  next_cursor?: string | null;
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
  next_evaluation_at?: string | null;
  update_history?: Array<{
    version: number;
    recorded_at: string;
    risk_level: ConnectionRisk;
    changes: string[];
  }>;

  latest_alert?: {
    alert_id: string;
    assessment_id: string;
    type: string;
    message: string;
    risk_level: ConnectionRisk;
    created_at: string;
    publish_status:
      | 'PENDING'
      | 'PUBLISHED'
      | 'FAILED'
      | 'SUPPRESSED';
  } | null;
}

export interface RescueOptionResponse {
  option_id: string;
  title: string;
  kind: 'ALTERNATE_TRAIN' | 'TRANSFER_ADJUSTMENT' | 'ASSISTANCE';
  feasible: boolean;
  selectable?: boolean;
  buffer_seconds: number | null;
  departure_station: string;
  arrival_station: string;
  departure_at: string | null;
  arrival_at: string | null;
  summary: string;
  caveat: string;
  train_number: string | null;
}

export interface RescueResponse {
  journey_id: string;
  journey_version: number;
  data_mode: DataMode;
  risk_level: ConnectionRisk;
  recommended: boolean;
  ticket_availability_verified: boolean;
  disclaimer: string;
  options: RescueOptionResponse[];
}


export type ScenePoint = [number, number, number];

export interface NavigationNode {
  label: string;
  x: number;
  y: number;
  scene_position: ScenePoint;
}

export interface NavigationSegment {
  from: string;
  to: string;
  mode: string;
  accessible: boolean;
  duration_seconds: number;
  distance_m: number;
  instruction: string;
  scene_points: ScenePoint[];
}

export interface NavigationResponse {
  station_code: string;
  data_mode: 'REPLAY';
  source: string;
  status: 'SIMULATED' | 'NO_ROUTE';
  physically_verified: boolean;
  stairs_excluded: boolean;
  duration_seconds: number | null;
  distance_m: number | null;
  from_platform?: string;
  to_platform?: string;
  segments: NavigationSegment[];
  personalized_transfer_seconds?: number | null;
  connection_assessment?: JourneyAssessment | null;
  scenario_preview?: boolean;
  journey_id?: string | null;
  journey_version?: number | null;
  nodes: Record<string, NavigationNode>;
  edges: Array<{
    from: string;
    to: string;
  }>;
  path: string[];
  instructions: string[];
  disclaimer: string;
}

export interface SharedJourneyResponse {
  journey_id: string;
  version: number;
  status: 'ACTIVE' | 'COMPLETED' | 'CANCELLED';
  data_mode: DataMode;
  connection_station: string;
  legs: Array<{
    train_number: string;
    origin_start_date: string;
    from_station: string;
    to_station: string;
    scheduled_departure: string;
    scheduled_arrival: string;
    train_status: string | null;
    freshness: string | null;
    platform: string | null;
    expected_arrival: string | null;
    expected_departure: string | null;
  }>;
  assessment: {
    risk_level: ConnectionRisk;
    buffer_seconds: number | null;
    evaluated_at: string;
    recommended_action: string;
  };
  latest_alert: {
    risk_level: ConnectionRisk;
    type: string;
    created_at: string;
  } | null;
  updated_at: string;
  read_only: boolean;
  expires_at: number;
}

export interface SharedJourneyResponse {
  journey_id: string;
  version: number;
  status: 'ACTIVE' | 'COMPLETED' | 'CANCELLED';
  data_mode: DataMode;
  connection_station: string;
  legs: Array<{
    train_number: string;
    origin_start_date: string;
    from_station: string;
    to_station: string;
    scheduled_departure: string;
    scheduled_arrival: string;
    train_status: string | null;
    freshness: string | null;
    platform: string | null;
    expected_arrival: string | null;
    expected_departure: string | null;
  }>;
  assessment: {
    risk_level: ConnectionRisk;
    buffer_seconds: number | null;
    evaluated_at: string;
    recommended_action: string;
  };
  latest_alert: {
    risk_level: ConnectionRisk;
    type: string;
    created_at: string;
  } | null;
  updated_at: string;
  read_only: boolean;
  expires_at: number;
}

export interface ReplayStepResponse {
  scenario: string;
  data_mode: 'REPLAY';
  base_time: string;
  offset_minutes: number;
  step_index: number;
  total_steps: number;
  label: string;
  platform_changed: boolean;
  plan_b_recommended: boolean;
  assessment: JourneyAssessment;
}
