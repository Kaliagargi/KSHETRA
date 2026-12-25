"""Pass or fail. The limits live in a file that is agreed before the test."""

from __future__ import annotations

import operator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

COMPARE = {">=": operator.ge, "<=": operator.le, ">": operator.gt}


@dataclass(frozen=True, slots=True)
class GateResult:
    name: str
    passed: bool
    value: float | None
    rule: str


def check_gates(scores: dict[str, Any], gates_file: Path) -> list[GateResult]:
    """A score that is missing or not a number fails its gate."""
    out = []
    for gate in yaml.safe_load(gates_file.read_text())["gates"]:
        value = scores.get(str(gate["depth_cm"]), {}).get(gate["sites"], {}).get(gate["score"])
        passed = value is not None and bool(COMPARE[gate["is"]](value, gate["limit"]))
        out.append(GateResult(gate["name"], passed, value, f"{gate['is']} {gate['limit']}"))
    return out
