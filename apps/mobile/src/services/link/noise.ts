import { chacha20poly1305 } from '@noble/ciphers/chacha.js';
import { x25519 } from '@noble/curves/ed25519.js';
import { hmac } from '@noble/hashes/hmac.js';
import { sha256 } from '@noble/hashes/sha2.js';

/**
 * Noise_NK_25519_ChaChaPoly_SHA256, the phone's side. The PC's side, and why this
 * protocol, is in apps/desktop/src/jarvis_desktop/link/noise.py. The cryptography
 * itself comes from the audited @noble libraries.
 */
const NAME = bytes('Noise_NK_25519_ChaChaPoly_SHA256');
const PROLOGUE = bytes('jarvis-link-1');
const NOTHING = new Uint8Array(0);
export const KEY_LEN = 32;
export const TAG_LEN = 16;
export const MAX_MESSAGE = 65535;

export function bytes(text: string): Uint8Array {
  return new TextEncoder().encode(text);
}

function join(...parts: Uint8Array[]): Uint8Array {
  const out = new Uint8Array(parts.reduce((n, p) => n + p.length, 0));
  let at = 0;
  for (const p of parts) {
    out.set(p, at);
    at += p.length;
  }
  return out;
}

function hkdf(chainingKey: Uint8Array, material: Uint8Array): [Uint8Array, Uint8Array] {
  const temp = hmac(sha256, chainingKey, material);
  const first = hmac(sha256, temp, Uint8Array.of(1));
  return [first, hmac(sha256, temp, join(first, Uint8Array.of(2)))];
}

/** One direction. The counter makes a repeated, dropped or reordered message fail. */
export class Cipher {
  private n = 0;
  constructor(private readonly key: Uint8Array) {}

  private nonce(): Uint8Array {
    const nonce = new Uint8Array(12);
    const view = new DataView(nonce.buffer);
    view.setUint32(4, this.n >>> 0, true);
    view.setUint32(8, Math.floor(this.n / 2 ** 32), true);
    this.n += 1;
    return nonce;
  }

  encrypt(plaintext: Uint8Array, ad: Uint8Array = NOTHING): Uint8Array {
    return chacha20poly1305(this.key, this.nonce(), ad).encrypt(plaintext);
  }

  /** Throws when the other side did not seal it. */
  decrypt(ciphertext: Uint8Array, ad: Uint8Array = NOTHING): Uint8Array {
    return chacha20poly1305(this.key, this.nonce(), ad).decrypt(ciphertext);
  }
}

export interface Session {
  payload: Uint8Array;
  reading: Cipher;
  writing: Cipher;
}

export class Initiator {
  readonly hello: Uint8Array;
  private h: Uint8Array;
  private ck: Uint8Array;

  /** `ephemeral`: 32 fresh random bytes. */
  constructor(
    pcKey: Uint8Array,
    private readonly ephemeral: Uint8Array,
    payload: Uint8Array = NOTHING,
    prologue: Uint8Array = PROLOGUE,
  ) {
    this.h = NAME;
    this.ck = NAME;
    this.mixHash(prologue);
    this.mixHash(pcKey);
    const mine = x25519.getPublicKey(ephemeral);
    this.mixHash(mine);
    const sealed = this.mixKey(x25519.getSharedSecret(ephemeral, pcKey)).encrypt(payload, this.h);
    this.mixHash(sealed);
    this.hello = join(mine, sealed);
  }

  /** Throws unless the answer comes from the PC with that key. */
  finish(reply: Uint8Array): Session {
    if (reply.length < KEY_LEN + TAG_LEN) throw new Error('message too short');
    const theirs = reply.slice(0, KEY_LEN);
    const sealed = reply.slice(KEY_LEN);
    this.mixHash(theirs);
    const cipher = this.mixKey(x25519.getSharedSecret(this.ephemeral, theirs));
    const payload = cipher.decrypt(sealed, this.h);
    const [writing, reading] = hkdf(this.ck, NOTHING);
    return { payload, reading: new Cipher(reading), writing: new Cipher(writing) };
  }

  private mixHash(data: Uint8Array): void {
    this.h = sha256(join(this.h, data));
  }

  private mixKey(material: Uint8Array): Cipher {
    const [ck, key] = hkdf(this.ck, material);
    this.ck = ck;
    return new Cipher(key);
  }
}
