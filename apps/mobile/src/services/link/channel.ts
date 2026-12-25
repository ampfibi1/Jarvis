import { MAX_MESSAGE, TAG_LEN, bytes, type Session } from './noise';

/** Whole messages in sealed pieces, as in apps/desktop/src/jarvis_desktop/link/channel.py. */
export const CHUNK = MAX_MESSAGE - TAG_LEN - 1;
const MORE = 0;
const LAST = 1;

export class Channel {
  private parts: Uint8Array[] = [];
  constructor(private readonly session: Session) {}

  seal(data: Uint8Array): Uint8Array[] {
    const out: Uint8Array[] = [];
    for (let at = 0; at === 0 || at < data.length; at += CHUNK) {
      const piece = data.subarray(at, at + CHUNK);
      const plain = new Uint8Array(piece.length + 1);
      plain[0] = at + CHUNK >= data.length ? LAST : MORE;
      plain.set(piece, 1);
      out.push(this.session.writing.encrypt(plain));
    }
    return out;
  }

  /** The message once its last piece is here, else null. Throws when a piece is not genuine. */
  open(sealed: Uint8Array): Uint8Array | null {
    const plain = this.session.reading.decrypt(sealed);
    if (plain[0] !== LAST && plain[0] !== MORE) throw new Error('unknown kind of message');
    this.parts.push(plain.subarray(1));
    if (plain[0] === MORE) return null;
    const whole = new Uint8Array(this.parts.reduce((n, p) => n + p.length, 0));
    let at = 0;
    for (const p of this.parts) {
      whole.set(p, at);
      at += p.length;
    }
    this.parts = [];
    return whole;
  }
}

/** `{...}` as JSON, a line break, the body. */
export function pack(head: Record<string, unknown>, body?: Uint8Array): Uint8Array {
  const line = bytes(`${JSON.stringify(head)}\n`);
  if (!body?.length) return line;
  const out = new Uint8Array(line.length + body.length);
  out.set(line);
  out.set(body, line.length);
  return out;
}

export function unpack(message: Uint8Array): { head: Record<string, unknown>; body: Uint8Array } {
  const end = message.indexOf(10);
  const line = end < 0 ? message : message.subarray(0, end);
  const head = JSON.parse(new TextDecoder().decode(line)) as Record<string, unknown>;
  return { head, body: end < 0 ? new Uint8Array(0) : message.subarray(end + 1) };
}
