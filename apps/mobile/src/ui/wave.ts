/** Microphone level in dBFS to 0..1: a quiet room is still, normal speech is full. */
export function loudness(db: number | undefined): number {
  if (db === undefined || !Number.isFinite(db)) return 0;
  return Math.min(1, Math.max(0, (db + 52) / 36));
}
