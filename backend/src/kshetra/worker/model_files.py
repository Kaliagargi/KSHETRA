"""Checks the model files before anything opens them."""

from __future__ import annotations

import base64
import hashlib
import logging
from collections.abc import Callable
from pathlib import Path

from soil_model.artifact import ModelBundle, read_bundle

from kshetra.domain.errors import ModelRefused

CHECKSUMS, SIGNATURE = "SHA256SUMS", "SHA256SUMS.sig"
Verify = Callable[[bytes, bytes], bool]  # (message, signature)
log = logging.getLogger(__name__)


def verify_model(folder: Path, verify: Verify | None, allow_unsigned: bool) -> None:
    """The list of fingerprints must be signed, and every file must match the list.

    An unsigned model is accepted only when the settings allow it by name. The fingerprints
    are checked in both cases.
    """
    listed = (folder / CHECKSUMS).read_bytes()
    signature = folder / SIGNATURE
    if signature.exists() and verify is not None:
        if not verify(listed, base64.b64decode(signature.read_text())):
            raise ModelRefused("signature")
    elif not allow_unsigned:
        raise ModelRefused("not signed")
    else:
        log.warning("unsigned_model_allowed")
    lines = [line.split("  ", 1) for line in listed.decode().splitlines()]
    expected = {name: fingerprint for fingerprint, name in lines}
    present = {p.name for p in folder.iterdir()} - {CHECKSUMS, SIGNATURE}
    if present != expected.keys():
        raise ModelRefused("files do not match the list")
    for name, fingerprint in expected.items():
        if hashlib.sha256((folder / name).read_bytes()).hexdigest() != fingerprint:
            raise ModelRefused(name)


def load_model(folder: Path, verify: Verify | None, allow_unsigned: bool) -> ModelBundle:
    verify_model(folder, verify, allow_unsigned)
    return read_bundle(folder)


def kms_verifier(key_id: str, region: str) -> Verify:
    import boto3

    client = boto3.client("kms", region_name=region)

    def verify(message: bytes, signature: bytes) -> bool:
        try:
            reply = client.verify(
                KeyId=key_id,
                Message=hashlib.sha256(message).digest(),
                MessageType="DIGEST",
                Signature=signature,
                SigningAlgorithm="ECDSA_SHA_256",
            )
        except client.exceptions.KMSInvalidSignatureException:
            return False
        return bool(reply["SignatureValid"])

    return verify
