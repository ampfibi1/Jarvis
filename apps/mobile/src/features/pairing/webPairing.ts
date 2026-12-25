import { PAIR_CODE_LEN, cleanPairCode } from './pairCode';
import { t } from '../../i18n/language';

/** The code in `https://<pc>/pair#c=ABCD2345`, or '' if there is no valid one. */
export function codeFromHash(hash: string): string {
  const code = cleanPairCode(new URLSearchParams(hash.replace(/^#/, '')).get('c') ?? '');
  return code.length === PAIR_CODE_LEN ? code : '';
}

/** A readable default name, e.g. "iPhone" or "Mac browser". */
export function guessDeviceName(userAgent: string): string {
  if (/iPhone/.test(userAgent)) return 'iPhone';
  if (/iPad/.test(userAgent)) return 'iPad';
  if (/Android/.test(userAgent)) return t('Android browser');
  if (/Macintosh/.test(userAgent)) return t('Mac browser');
  if (/Windows/.test(userAgent)) return t('Windows browser');
  if (/CrOS/.test(userAgent)) return t('Chromebook');
  if (/Linux/.test(userAgent)) return t('Linux browser');
  return t('Browser');
}
