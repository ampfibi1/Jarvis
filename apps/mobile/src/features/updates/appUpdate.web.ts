import type { BigUpdate } from './newer';

// A browser gets the newest version with every visit.
export function useAppUpdates(): void {}
export function useBigUpdate(): BigUpdate | null {
  return null;
}
export function useSmallUpdate(): boolean {
  return false;
}
export function startNow(): void {}
