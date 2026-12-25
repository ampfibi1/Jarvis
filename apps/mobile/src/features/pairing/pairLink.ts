/**
 * The QR code in the PC's JARVIS window is a link in one of two forms:
 *   https://<relay>/pair#k=<PC's key>&c=<one-time code>&i=<room>[&d=<addresses>]
 *   jarvis://pair?k=<PC's key>&c=<one-time code>&d=<addresses>[&i=<room>&r=<relay>]
 *
 * The first opens JARVIS in a browser when a camera app reads it; the app here reads
 * both. A link that was only opened, not scanned in the app, still needs one tap.
 */
import { LINK_BASE } from '../../services/link/api';
import { linkTarget, type LinkTarget } from '../../services/link/target';
import { PAIR_CODE_LEN, cleanPairCode } from './pairCode';

export type PairTarget = { baseUrl: string; code: string; link?: LinkTarget };

export type PairFields = Partial<Record<'k' | 'c' | 'i' | 'd' | 'r' | 'u', string | null>>;

export function pairTarget(fields: PairFields, relay?: string): PairTarget | null {
  const by = relay ?? (RELAY.test(fields.r ?? '') ? fields.r : undefined);
  const link = linkTarget({ key: fields.k, relay: by, room: fields.i, direct: fields.d });
  const code = cleanPairCode(fields.c ?? '');
  if (!link || code.length !== PAIR_CODE_LEN || !/^[A-Z0-9]+$/.test(code)) return null;
  return { baseUrl: LINK_BASE, code, link };
}

export function fieldsOf(query: string): PairFields {
  return Object.fromEntries(new URLSearchParams(query));
}

const RELAY = /^https:\/\/[a-z0-9.-]+(?::\d+)?$/;
const HTTPS = /^(https:\/\/[a-z0-9.-]+(?::\d+)?)\/pair#(.+)$/i;
const APP = /^jarvis:\/\/pair\/?\?(.+)$/i;

/** What a scanned code holds; 'old' for a PC with a JARVIS before 0.9; null if not ours. */
export function parsePairLink(text: string): PairTarget | 'old' | null {
  const t = text.trim();
  const web = HTTPS.exec(t);
  if (web?.[1] && web[2]) {
    const fields = fieldsOf(web[2]);
    return pairTarget(fields, web[1].toLowerCase()) ?? (fields.c && !fields.k ? 'old' : null);
  }
  const app = APP.exec(t);
  if (!app?.[1]) return null;
  const fields = fieldsOf(app[1]);
  return pairTarget(fields) ?? (fields.u ? 'old' : null);
}
