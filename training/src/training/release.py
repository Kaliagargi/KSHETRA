"""Pack a fitted model into plain arrays, with fingerprints and a model card, and sign it."""

from __future__ import annotations

import base64
import hashlib
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
from soil_model.artifact import MANIFEST
from soil_model.features import FEATURE_VERSION, feature_names

CHECKSUMS = "SHA256SUMS"
SIGNATURE = "SHA256SUMS.sig"


def forest_arrays(forest: Any) -> dict[str, np.ndarray]:
    """All trees of a scikit-learn forest, joined into arrays. A classifier gives P(dry)."""
    parts: dict[str, list[np.ndarray]] = {
        k: [] for k in ("feature", "threshold", "left", "right", "value")
    }
    roots, offset = [], 0
    for tree in (e.tree_ for e in forest.estimators_):
        leaf = tree.children_left < 0
        value = tree.value[:, 0, :]
        answer = value[:, 0] if value.shape[1] == 1 else value[:, 1] / value.sum(axis=1)
        parts["feature"].append(np.where(leaf, 0, tree.feature).astype(np.int32))
        parts["threshold"].append(tree.threshold)
        parts["left"].append(np.where(leaf, -1, tree.children_left + offset).astype(np.int32))
        parts["right"].append(np.where(leaf, -1, tree.children_right + offset).astype(np.int32))
        parts["value"].append(answer.astype(np.float32))
        roots.append(offset)
        offset += tree.node_count
    return {k: np.concatenate(v) for k, v in parts.items()} | {
        "roots": np.array(roots, dtype=np.int32)
    }


def pack(
    folder: Path,
    version: str,
    status: str,
    elevation_m: float,
    limits: dict[str, tuple[float, float]],
    depths: list[dict[str, Any]],
    card: str,
) -> None:
    """Write a new model folder.

    Each depth holds the manifest fields plus `forest`, and may hold `dry_model` with its own
    `forest`. An existing folder is never changed.
    """
    folder.mkdir(parents=True)
    entries = []
    for depth in depths:
        entry = {k: v for k, v in depth.items() if k not in ("forest", "dry_model")}
        entry["file"] = f"forest_{depth['depth_cm']}cm.npz"
        np.savez_compressed(
            folder / entry["file"], allow_pickle=False, **forest_arrays(depth["forest"])
        )
        if dry := depth.get("dry_model"):
            name = f"dry_{depth['depth_cm']}cm.npz"
            np.savez_compressed(folder / name, allow_pickle=False, **forest_arrays(dry["forest"]))
            entry["dry_model"] = {k: v for k, v in dry.items() if k != "forest"} | {"file": name}
        entries.append(entry)
    meta = {
        "version": version,
        "status": status,
        "feature_version": FEATURE_VERSION,
        "feature_names": feature_names(),
        "elevation_m": elevation_m,
        "limits": limits,
        "depths": entries,
    }
    (folder / MANIFEST).write_text(json.dumps(meta, indent=1) + "\n")
    (folder / "MODEL_CARD.md").write_text(card)
    write_checksums(folder)


def write_checksums(folder: Path) -> None:
    files = sorted(p for p in folder.iterdir() if p.name not in (CHECKSUMS, SIGNATURE))
    lines = [f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}" for p in files]
    (folder / CHECKSUMS).write_text("\n".join(lines) + "\n")


def sign(folder: Path, gates_passed: bool, signer: Callable[[bytes], bytes]) -> None:
    """Sign the list of fingerprints. A model that failed a gate is never signed."""
    if not gates_passed:
        raise RuntimeError("this model failed a gate and cannot be signed")
    signature = signer((folder / CHECKSUMS).read_bytes())
    (folder / SIGNATURE).write_text(base64.b64encode(signature).decode() + "\n")


def kms_signer(key_id: str) -> Callable[[bytes], bytes]:
    """Signs with an AWS key that never leaves AWS."""
    import boto3

    client = boto3.client("kms")

    def run(message: bytes) -> bytes:
        reply = client.sign(
            KeyId=key_id,
            Message=hashlib.sha256(message).digest(),
            MessageType="DIGEST",
            SigningAlgorithm="ECDSA_SHA_256",
        )
        return bytes(reply["Signature"])

    return run
