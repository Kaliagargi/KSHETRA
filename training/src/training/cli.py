"""The only way to start anything. Without --approved, a command explains itself and stops."""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pandas as pd
from soil_model.features import feature_names

from training import evaluate, legacy, release
from training.config import RunConfig, load_config
from training.fit import fit_depth, tune
from training.gates import GateResult, check_gates
from training.runlog import code_version, save_run
from training.sources import nasa_power, noaa_crn
from training.table import build_table, fingerprint

ROOT = Path.cwd()
RAW, TABLES, RUNS, MODELS = ROOT / "data/raw", ROOT / "data/tables", ROOT / "runs", ROOT / "models"
SOURCES = ("noaa_crn", "nasa_power")


def run_plan(args: argparse.Namespace) -> None:
    plans = {"noaa_crn": noaa_crn.plan, "nasa_power": nasa_power.plan}
    print(plans[args.source]())


def run_fetch(args: argparse.Namespace) -> None:
    folder = RAW / args.source
    if args.source == "noaa_crn":
        count = noaa_crn.fetch(folder)
    else:
        _, stations = noaa_crn.read(RAW / "noaa_crn")
        count = nasa_power.fetch(folder, stations, "2010-01-01", "2025-12-31")
    print(f"{count} new files in {folder}")


def run_table(args: argparse.Namespace) -> None:
    config = load_config(args.config)
    readings, stations = noaa_crn.read(RAW / "noaa_crn")
    table, removed = build_table(readings, nasa_power.read(RAW / "nasa_power"), stations, config)
    TABLES.mkdir(parents=True, exist_ok=True)
    table.to_parquet(TABLES / f"{config.name}.parquet")
    print(f"{len(table)} rows, fingerprint {fingerprint(table)[:12]}")
    print(json.dumps({"removed readings": removed}))


def run_fit(args: argparse.Namespace) -> None:
    """Test, then fit on everything and pack. The test scores belong to the method."""
    config = load_config(args.config)
    commit = code_version(ROOT)
    table = pd.read_parquet(TABLES / f"{config.name}.parquet")
    scores, depths = train_all(table, config)
    folder = RUNS / config.name
    save_run(folder, config, commit, fingerprint(table), {"scores": scores})
    names = feature_names()
    limits = {n: (float(table[n].min()), float(table[n].max())) for n in names}
    card = model_card(config, scores)
    release.pack(
        folder / "model", config.name, "candidate", config.elevation_m, limits, depths, card
    )
    print(json.dumps(scores, indent=1))


def train_all(
    table: pd.DataFrame, config: RunConfig
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    scores: dict[str, Any] = {}
    depths = []
    for depth in config.depths_cm:
        rows = table[table["depth_cm"] == depth].reset_index(drop=True)
        tested, _ = evaluate.cross_test(rows, config)
        scores[str(depth)] = evaluate.score(tested, config)
        fitted = fit_depth(rows, tune(rows, config.search, config.seed), config)
        entry: dict[str, Any] = {
            "depth_cm": depth,
            "forest": fitted.forest,
            "model_weight": fitted.settings.model_weight,
            "balance_store": fitted.store,
            "balance_slope": float(fitted.balance.coef_[0]),
            "balance_start": float(fitted.balance.intercept_),
            **evaluate.range_table(tested, config.dry_limit),
        }
        if fitted.dry_forest is not None:
            entry["dry_model"] = {
                "forest": fitted.dry_forest,
                **evaluate.dry_table(tested, config.dry_limit),
            }
        depths.append(entry)
    return scores, depths


def model_card(config: RunConfig, scores: dict[str, Any]) -> str:
    lines = [
        f"# {config.name}", "", "Status: candidate. Not checked in India.", "",
        "| Depth | Error, all | Error, warm | Water balance, warm |", "|---|---|---|---|",
    ]  # fmt: skip
    for depth, s in scores.items():
        warm = s.get("warm", {})
        cells = [s["all"]["error"], warm.get("error"), warm.get("error_balance")]
        text = " | ".join("not tested" if c is None else f"{c:.1f}" for c in cells)
        lines.append(f"| {depth} cm | {text} |")
    return "\n".join(lines) + "\n"


def gates_for(run: str) -> list[GateResult]:
    scores = json.loads((RUNS / run / "run.json").read_text())["scores"]
    return check_gates(scores, ROOT / "training/gates.yaml")


def run_gates(args: argparse.Namespace) -> None:
    results = gates_for(args.run)
    for r in results:
        value = "missing" if r.value is None else f"{r.value:.2f}"
        print(f"{'pass' if r.passed else 'FAIL'}  {r.name}: {value} (needs {r.rule})")
    if not all(r.passed for r in results):
        sys.exit(1)


def run_release(args: argparse.Namespace) -> None:
    passed = all(r.passed for r in gates_for(args.run))
    signer = release.kms_signer(os.environ["SIGNING_KEY_ID"])
    release.sign(RUNS / args.run / "model", passed, signer)
    print("signed")


def run_repack(args: argparse.Namespace) -> None:
    legacy.repack(args.old, MODELS / "v0.1")
    print(f"written to {MODELS / 'v0.1'}")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="training")
    commands = parser.add_subparsers(dest="command", required=True)

    def add(
        name: str, run: Callable[[argparse.Namespace], None], about: str, guarded: bool
    ) -> argparse.ArgumentParser:
        sub = commands.add_parser(name, help=about)
        sub.set_defaults(handler=run, about=about, guarded=guarded)
        if guarded:
            sub.add_argument("--approved", action="store_true")
        return sub

    add("plan", run_plan, "show what a download would fetch", False).add_argument(
        "source", choices=SOURCES
    )
    add("fetch", run_fetch, "download a source", True).add_argument("source", choices=SOURCES)
    for name, run, about in (
        ("table", run_table, "clean and join the downloads into a training table"),
        ("fit", run_fit, "tune, test and fit the models"),
    ):
        add(name, run, about, True).add_argument("--config", type=Path, required=True)
    add("gates", run_gates, "check a run against the release gates", False).add_argument("run")
    add("release", run_release, "sign a run that passed its gates", True).add_argument("run")
    add("repack-v01", run_repack, "rewrite model v0.1 in the safe format", True).add_argument(
        "old", type=Path
    )
    args = parser.parse_args(argv)
    if args.guarded and not args.approved:
        print(f"This would {args.about}. Add --approved to do it.")
        return
    args.handler(args)


if __name__ == "__main__":
    main()
