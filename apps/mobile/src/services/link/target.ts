/** Where a PC is and how to know that it is really that PC. Comes from its QR code. */
export interface LinkTarget {
  /** The PC's public key, base64url. */
  key: string;
  /** `https://relay.example.com` and the PC's room there. */
  relay?: string;
  room?: string;
  /** `192.168.1.5:8766`: the PC in the home network. */
  direct: string[];
}

const KEY = /^[A-Za-z0-9_-]{43}$/;
const ROOM = /^[A-Za-z0-9_-]{22}$/;
// Home networks only, so that a QR code cannot send the phone to any other place.
const DIRECT = /^(10\.\d{1,3}|192\.168|172\.(1[6-9]|2\d|3[01]))(\.\d{1,3}){2}:\d{2,5}$/;

export function directAddresses(raw: unknown): string[] {
  if (!Array.isArray(raw)) return [];
  return raw.filter((a): a is string => typeof a === 'string' && DIRECT.test(a)).slice(0, 3);
}

/** The addresses to keep after the PC told its own; null when there is nothing to change. */
export function newDirect(link: LinkTarget, told: unknown): string[] | null {
  const direct = directAddresses(told);
  if (direct.join() === link.direct.join()) return null;
  // Without a relay the known address is the only way back to the PC.
  return direct.length || link.relay ? direct : null;
}

export function linkTarget(fields: {
  key?: string | null;
  relay?: string | null;
  room?: string | null;
  direct?: string | null;
}): LinkTarget | null {
  if (!fields.key || !KEY.test(fields.key)) return null;
  const direct = directAddresses(fields.direct?.split(','));
  if (fields.relay && fields.room && ROOM.test(fields.room)) {
    return { key: fields.key, relay: fields.relay, room: fields.room, direct };
  }
  return direct.length ? { key: fields.key, direct } : null;
}

export function keyBytes(base64url: string): Uint8Array {
  const raw = atob(base64url.replace(/-/g, '+').replace(/_/g, '/'));
  return Uint8Array.from(raw, (c) => c.charCodeAt(0));
}
