"""Write down everything needed to repeat a run."""

from __future__ import annotations

import json
import platform
import subprocess
from dataclasses import asdict
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from typing import Any

from training.config import RunConfig


def code_version(repo: Path) -> str:
    """The commit, or an error if there are changes that were not saved."""

    def git(*args: str) -> str:
        done = subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True)
        return done.stdout.strip()

    if git("status", "--porcelain"):
        raise RuntimeError("commit your changes first, so that this run can be repeated")
    return git("rev-parse", "HEAD")


def save_run(
    folder: Path, config: RunConfig, commit: str, data: str, results: dict[str, Any]
) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    packages = ("numpy", "pandas", "scikit-learn")
    record = {
        "finished": datetime.now(UTC).isoformat(timespec="seconds"),
        "commit": commit,
        "data_fingerprint": data,
        "python": platform.python_version(),
        "packages": {p: version(p) for p in packages},
        "config": asdict(config),
        **results,
    }
    (folder / "run.json").write_text(json.dumps(record, indent=2) + "\n")
