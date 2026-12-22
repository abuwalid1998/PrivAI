"""Envelope encryption primitives (AES-256-GCM)."""
from __future__ import annotations

import os
from dataclasses import dataclass

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

NONCE = 12
TAG = 16


@dataclass
class Sealed:
    nonce: bytes
    ciphertext: bytes
    tag: bytes


def new_dek() -> bytes:
    return AESGCM.generate_key(bit_length=256)


def seal(key: bytes, plaintext: bytes, aad: bytes) -> Sealed:
    nonce = os.urandom(NONCE)
    out = AESGCM(key).encrypt(nonce, plaintext, aad)
    return Sealed(nonce, out[:-TAG], out[-TAG:])


def open_(key: bytes, sealed: Sealed, aad: bytes) -> bytes:
    """Raises cryptography.exceptions.InvalidTag if anything was altered."""
    return AESGCM(key).decrypt(sealed.nonce, sealed.ciphertext + sealed.tag, aad)


def aad(*parts: str) -> bytes:
    """Unambiguous (length-prefixed) binding of ciphertext to its context."""
    return b"".join(len(p.encode()).to_bytes(4, "big") + p.encode() for p in parts)
