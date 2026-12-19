// Shared true-scale engineering constants for Kalyan Junction (KYN)
// 1 Three.js unit = 1 real world meter (Wait: scaled by 0.1 so 1 unit = 10m for crisp GPU shadows & near/far precision?
// No: true 1 unit = 1 meter with tight shadow frustum [-160, 160] keeps real coach/gauge/human proportions crystal clear!)

export const SCALE_X = 1 / 1; // 1 unit = 1 real meter

// Station-aligned coordinate frame where +X points East-Northeast along the tracks
// and +Z points South-Southeast across the platforms (PF 1 -> PF 7).
export const STATION_LEN_M = 585;
export const stationX = (meters: number) => meters - 292.5;

// Real broad-gauge Indian Railways dimensions (meters)
export const BROAD_GAUGE_M = 1.676;
export const PLATFORM_HEIGHT_M = 1.1; // slightly elevated for clear aerial readability vs 0.84m
export const TRACK_GAP_M = 9.2; // pair of tracks between islands
export const BRIDGE_DECK_Y_M = 7.4; // above rail head for OHE catenary clearance (real IR ~6.2m+deck)
export const COACH_LEN_M = 21.5;
export const COACH_W_M = 3.25;
export const COACH_H_M = 3.95;

// Exact cross-track Z centers (in meters) aligned right over the real KYN satellite tracks
export const PF_SPECS = [
  { id: '1A', label: 'PF 1 / 1A', startM: 0, lengthM: 552, widthM: 11.5, z: -26.5, roofTone: 'blue' as const },
  { id: '2', label: 'PF 2 / 3', startM: 95, lengthM: 370, widthM: 12.2, z: -2.0, roofTone: 'red' as const },
  { id: '4', label: 'PF 4 / 5', startM: 0, lengthM: 568, widthM: 12.6, z: 22.8, roofTone: 'blue' as const },
  { id: '7', label: 'PF 6 / 7', startM: 0, lengthM: 585, widthM: 12.2, z: 47.6, roofTone: 'red' as const },
];

export const PF_Z_MAP: Record<string, number> = {
  '1A': -26.5,
  '2': -2.0,
  '4': 22.8,
  '7': 47.6,
};

// Track pair corridor Z centers sitting squarely inside the gaps between island platforms
export const TRACK_PAIR_ZS = [-14.2, 10.4, 35.2, 60.5];

// Real Kalyan Junction Foot Over Bridges visible on the Esri satellite orthophoto
export const FOB_SPECS = [
  { id: 'west', label: 'West Footbridge', meters: 155, widthM: 4.8 },
  { id: 'central', label: 'Central Footbridge', meters: 330, widthM: 5.6 },
  { id: 'east', label: 'East Skywalk', meters: 455, widthM: 4.2 },
];

// Satellite plane alignment so real KYN Esri z18 orthophoto aligns under our tracks
// Note: adjusted cleanly to frame the central station corridor and yard seamlessly.
export const SATELLITE_PLANE = {
  url: '/textures/kyn_satellite.jpg',
  widthM: 1009.25,
  heightM: 720.89,
  x: -10,
  z: -12,
  rotY: -0.356, // +20.4 deg to align real tracks horizontally along +X
};

export const CAMERA_HOME: { position: [number, number, number]; target: [number, number, number] } = {
  position: [-152, 66, 148],
  target: [12, 5, 8],
};