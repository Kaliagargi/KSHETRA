"""Private values are locked with AES-256-GCM. Each value has its own key, itself locked by a
master key that stays in AWS (or, on a developer's machine, in the settings)."""

from __future__ import annotations

import base64
import os
from typing import Any, Protocol
from uuid import UUID

import boto3
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

NONCE = 12


class MasterKey(Protocol):
    def new_key(self, context: str) -> tuple[bytes, bytes]:
        """A fresh 256-bit key, plain and locked."""
        ...

    def open_key(self, locked: bytes, context: str) -> bytes: ...


class KmsMasterKey:
    def __init__(self, key_id: str, region: str) -> None:
        self._kms: Any = boto3.client("kms", region_name=region)
        self._key_id = key_id

    def new_key(self, context: str) -> tuple[bytes, bytes]:
        reply = self._kms.generate_data_key(
            KeyId=self._key_id, KeySpec="AES_256", EncryptionContext={"user": context}
        )
        return reply["Plaintext"], reply["CiphertextBlob"]

    def open_key(self, locked: bytes, context: str) -> bytes:
        reply = self._kms.decrypt(
            KeyId=self._key_id, CiphertextBlob=locked, EncryptionContext={"user": context}
        )
        return bytes(reply["Plaintext"])


class LocalMasterKey:
    """For developers only. The key is base64 text of 32 random bytes."""

    def __init__(self, key: str) -> None:
        self._cipher = AESGCM(base64.b64decode(key))

    def new_key(self, context: str) -> tuple[bytes, bytes]:
        plain, nonce = AESGCM.generate_key(256), os.urandom(NONCE)
        return plain, nonce + self._cipher.encrypt(nonce, plain, context.encode())

    def open_key(self, locked: bytes, context: str) -> bytes:
        return self._cipher.decrypt(locked[:NONCE], locked[NONCE:], context.encode())


class EnvelopeCipher:
    """Stored as: length of locked key (2 bytes), locked key, nonce, locked text.

    The user's ID is part of the lock, so a value copied to another user cannot be opened.
    """

    def __init__(self, master: MasterKey) -> None:
        self._master = master

    def encrypt(self, user_id: UUID, text: str) -> bytes:
        plain, locked = self._master.new_key(str(user_id))
        nonce = os.urandom(NONCE)
        body = AESGCM(plain).encrypt(nonce, text.encode(), user_id.bytes)
        return len(locked).to_bytes(2, "big") + locked + nonce + body

    def decrypt(self, user_id: UUID, data: bytes) -> str:
        end = 2 + int.from_bytes(data[:2], "big")
        plain = self._master.open_key(data[2:end], str(user_id))
        nonce, body = data[end : end + NONCE], data[end + NONCE :]
        return AESGCM(plain).decrypt(nonce, body, user_id.bytes).decode()
