import { PAIR_CODE_LEN, cleanPairCode } from './pairCode';

/** The code in `https://<pc>/pair#c=ABCD2345`, or '' if there is no valid one. */
export function codeFromHash(hash: string): string {
  const code = cleanPairCode(new URLSearchParams(hash.replace(/^#/, '')).get('c') ?? '');
  return code.length === PAIR_CODE_LEN ? code : '';
}

/** A readable default name, e.g. "iPhone" or "Mac browser". */
export function guessDeviceName(userAgent: string): string {
  if (/iPhone/.test(userAgent)) return 'iPhone';
  if (/iPad/.test(userAgent)) return 'iPad';
  if (/Android/.test(userAgent)) return 'Android browser';
  if (/Macintosh/.test(userAgent)) return 'Mac browser';
  if (/Windows/.test(userAgent)) return 'Windows browser';
  if (/CrOS/.test(userAgent)) return 'Chromebook';
  if (/Linux/.test(userAgent)) return 'Linux browser';
  return 'Browser';
}
