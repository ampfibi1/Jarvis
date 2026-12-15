/**
 * The QR code shown in the PC's JARVIS window holds
 *   jarvis://pair?u=<https PC address>&c=<8-char one-time code>
 *
 * Only Tailscale addresses (*.ts.net, https) are accepted from a QR code or a
 * link, so a code planted on a web page cannot point the app at someone
 * else's server. The user still confirms with one tap before pairing.
 */
import { PAIR_CODE_LEN, cleanPairCode } from './pairCode';

export type PairTarget = { baseUrl: string; code: string };

export function parsePairLink(text: string): PairTarget | null {
  let u: URL;
  try {
    u = new URL(text.trim());
  } catch {
    return null;
  }
  if (u.protocol !== 'jarvis:') return null;
  // "jarvis://pair?..." parses with host "pair" (or pathname "//pair" on some engines).
  const target = (u.host || u.pathname.replace(/^\/+/, '')).toLowerCase();
  if (target !== 'pair') return null;
  return pairTargetFromParams(u.searchParams.get('u'), u.searchParams.get('c'));
}

export function pairTargetFromParams(
  rawUrl: string | null | undefined,
  rawCode: string | null | undefined,
): PairTarget | null {
  if (!rawUrl || !rawCode) return null;
  let pc: URL;
  try {
    pc = new URL(rawUrl);
  } catch {
    return null;
  }
  const host = pc.hostname.toLowerCase();
  if (pc.protocol !== 'https:' || pc.username || pc.password) return null;
  if (!/^[a-z0-9-]+(\.[a-z0-9-]+)*\.ts\.net$/.test(host)) return null;
  const code = cleanPairCode(rawCode);
  if (code.length !== PAIR_CODE_LEN || !/^[A-Z0-9]+$/.test(code)) return null;
  const port = pc.port ? `:${pc.port}` : '';
  return { baseUrl: `https://${host}${port}`, code };
}
