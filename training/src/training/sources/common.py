"""Downloads that keep the original file, its address, date and fingerprint."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import httpx


@dataclass(frozen=True, slots=True)
class Plan:
    """What a download would do. Making a plan downloads no data."""

    source: str
    requests: int
    about_mb: float
    note: str

    def __str__(self) -> str:
        return f"{self.source}: {self.requests} requests, about {self.about_mb:.0f} MB. {self.note}"


def save_raw(folder: Path, name: str, url: str, data: bytes) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_bytes(data)
    record = {
        "url": url,
        "downloaded": datetime.now(UTC).isoformat(timespec="seconds"),
        "sha256": hashlib.sha256(data).hexdigest(),
    }
    (folder / f"{name}.json").write_text(json.dumps(record) + "\n")


def is_saved(folder: Path, name: str) -> bool:
    """True when the file is there and complete, so a broken download can be continued."""
    data, record = folder / name, folder / f"{name}.json"
    if not (data.exists() and record.exists()):
        return False
    return bool(
        json.loads(record.read_text())["sha256"] == hashlib.sha256(data.read_bytes()).hexdigest()
    )


def download_all(folder: Path, files: Iterable[tuple[str, str]]) -> int:
    """Download (name, url) pairs that are not saved yet. Returns how many were fetched."""
    fetched = 0
    transport = httpx.HTTPTransport(retries=3)
    with httpx.Client(timeout=60, transport=transport, follow_redirects=True) as client:
        for name, url in files:
            if is_saved(folder, name):
                continue
            reply = client.get(url)
            reply.raise_for_status()
            save_raw(folder, name, url, reply.content)
            fetched += 1
    return fetched
