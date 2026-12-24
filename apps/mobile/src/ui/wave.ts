import type { Body } from './water/sim';

/** The outline of a resting body of water: round ends as on a capsule, uneven sides. */
export function waterPath([x0, y0, half, thick]: Body): string {
  const long = Math.min(1, Math.max(0, half / thick - 1) / 2); // 0 a drop, 1 a stream
  const upper: string[] = [];
  const lower: string[] = [];
  for (let i = 0; i <= 96; i++) {
    const x = (i / 48 - 1) * half;
    const out = Math.max(0, Math.abs(x) - Math.max(0, half - thick)) / thick;
    const tip = Math.sqrt(Math.max(0, 1 - out * out));
    const middle = y0 + long * thick * 0.12 * Math.sin(x * 0.042);
    const up = thick * tip * (0.95 + 0.1 * Math.sin(x * 0.06 + 1));
    const down = thick * tip * (0.95 + 0.1 * Math.sin(x * 0.05 + 2));
    upper.push(`${(x0 + x).toFixed(1)} ${(middle - up).toFixed(1)}`);
    lower.unshift(`${(x0 + x).toFixed(1)} ${(middle + down).toFixed(1)}`);
  }
  return `M${[...upper, ...lower].join('L')}Z`;
}

/** Microphone level in dBFS to 0..1: a quiet room is still, normal speech is full. */
export function loudness(db: number | undefined): number {
  if (db === undefined || !Number.isFinite(db)) return 0;
  return Math.min(1, Math.max(0, (db + 52) / 36));
}
