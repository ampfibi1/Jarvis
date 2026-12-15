export const PAIR_CODE_LEN = 8;

/** Codes are 8 chars; accept spaces/dashes and lower case when typing. */
export function cleanPairCode(raw: string): string {
  return raw.replace(/[\s-]/g, '').toUpperCase();
}
