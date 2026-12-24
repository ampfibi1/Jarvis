"""Noise_NK_25519_ChaChaPoly_SHA256 (https://noiseprotocol.org/noise.html, revision 34).

The phone knows this PC's public key from the QR code, so nobody between the two can
pose as the PC, and without that key nobody can even start a conversation. Fresh keys
for every connection: a key stolen later does not open recorded traffic.

Same protocol in apps/mobile/src/services/link/noise.ts. Only the primitives of the
``cryptography`` package are used.
"""

from __future__ import annotations

import hashlib
import hmac

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305

NAME = b"Noise_NK_25519_ChaChaPoly_SHA256"
PROLOGUE = b"jarvis-link-1"
KEY_LEN = 32
TAG_LEN = 16
MAX_MESSAGE = 65535


class NoiseError(Exception):
    """The other side does not have the right key, or the bytes were changed."""


def public_key(private: bytes) -> bytes:
    return X25519PrivateKey.from_private_bytes(private).public_key().public_bytes_raw()


def _dh(private: bytes, public: bytes) -> bytes:
    try:
        return X25519PrivateKey.from_private_bytes(private).exchange(
            X25519PublicKey.from_public_bytes(public)
        )
    except ValueError:  # wrong length, or a point that gives an all-zero secret
        raise NoiseError("invalid key") from None


def _hkdf(chaining_key: bytes, material: bytes) -> tuple[bytes, bytes]:
    temp = hmac.digest(chaining_key, material, "sha256")
    first = hmac.digest(temp, b"\x01", "sha256")
    return first, hmac.digest(temp, first + b"\x02", "sha256")


class Cipher:
    """One direction. The counter makes a repeated, dropped or reordered message fail."""

    def __init__(self, key: bytes) -> None:
        self._aead = ChaCha20Poly1305(key)
        self._n = 0

    def _nonce(self) -> bytes:
        nonce = bytes(4) + self._n.to_bytes(8, "little")
        self._n += 1
        return nonce

    def encrypt(self, plaintext: bytes, ad: bytes = b"") -> bytes:
        return self._aead.encrypt(self._nonce(), plaintext, ad)

    def decrypt(self, ciphertext: bytes, ad: bytes = b"") -> bytes:
        try:
            return self._aead.decrypt(self._nonce(), ciphertext, ad)
        except InvalidTag:
            raise NoiseError("message was not sealed by the other side") from None


class _Symmetric:
    def __init__(self, responder_public: bytes, prologue: bytes) -> None:
        self.h = NAME  # exactly 32 bytes, so it is used as it is
        self.ck = NAME
        self.cipher: Cipher | None = None
        self.mix_hash(prologue)
        self.mix_hash(responder_public)

    def mix_hash(self, data: bytes) -> None:
        self.h = hashlib.sha256(self.h + data).digest()

    def mix_key(self, material: bytes) -> None:
        self.ck, key = _hkdf(self.ck, material)
        self.cipher = Cipher(key)

    def seal(self, plaintext: bytes) -> bytes:
        assert self.cipher is not None
        out = self.cipher.encrypt(plaintext, self.h)
        self.mix_hash(out)
        return out

    def open(self, ciphertext: bytes) -> bytes:
        assert self.cipher is not None
        out = self.cipher.decrypt(ciphertext, self.h)
        self.mix_hash(ciphertext)
        return out

    def split(self) -> tuple[Cipher, Cipher]:
        first, second = _hkdf(self.ck, b"")
        return Cipher(first), Cipher(second)


def respond(
    private: bytes,
    hello: bytes,
    payload: bytes = b"",
    *,
    ephemeral: bytes | None = None,
    prologue: bytes = PROLOGUE,
) -> tuple[bytes, Cipher, Cipher]:
    """Answer a phone's first message: (reply, cipher to read with, cipher to write with)."""
    if len(hello) < KEY_LEN + TAG_LEN:
        raise NoiseError("message too short")
    state = _Symmetric(public_key(private), prologue)
    theirs = hello[:KEY_LEN]
    state.mix_hash(theirs)
    state.mix_key(_dh(private, theirs))
    state.open(hello[KEY_LEN:])
    ours = ephemeral or X25519PrivateKey.generate().private_bytes_raw()
    state.mix_hash(public_key(ours))
    state.mix_key(_dh(ours, theirs))
    reply = public_key(ours) + state.seal(payload)
    reading, writing = state.split()
    return reply, reading, writing


class Initiator:
    """The phone's side. JARVIS on the PC never uses it; tests and ``doctor`` do."""

    def __init__(
        self,
        responder_public: bytes,
        payload: bytes = b"",
        *,
        ephemeral: bytes | None = None,
        prologue: bytes = PROLOGUE,
    ) -> None:
        self._state = _Symmetric(responder_public, prologue)
        self._e = ephemeral or X25519PrivateKey.generate().private_bytes_raw()
        self._state.mix_hash(public_key(self._e))
        self._state.mix_key(_dh(self._e, responder_public))
        self.hello = public_key(self._e) + self._state.seal(payload)

    def finish(self, reply: bytes) -> tuple[bytes, Cipher, Cipher]:
        """(payload, cipher to read with, cipher to write with)."""
        if len(reply) < KEY_LEN + TAG_LEN:
            raise NoiseError("message too short")
        theirs = reply[:KEY_LEN]
        self._state.mix_hash(theirs)
        self._state.mix_key(_dh(self._e, theirs))
        payload = self._state.open(reply[KEY_LEN:])
        writing, reading = self._state.split()
        return payload, reading, writing
