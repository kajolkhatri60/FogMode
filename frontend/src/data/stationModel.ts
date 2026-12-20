// Illustrative coach geometry for the station 3D model.
// Not verified railway coach positions.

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
