import json
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from soil_model.artifact import read_bundle
from soil_model.dryness import predict_depths
from soil_model.features import build_features, feature_names, weather_frame
from soil_model.types import WeatherDay
from training.clean import clean
from training.config import CleanRules, FoldRules, RunConfig, SearchSpace, load_config
from training.gates import check_gates
from training.splits import Leak, check_no_leak, site_folds, site_groups
from training.table import build_table, fingerprint
from training.target import wetness

from training import cli, evaluate, release

HERE = Path(__file__).parents[1]
CONFIG = RunConfig(
    name="test", seed=1, depths_cm=(5,), train_years=(2011, 2021), test_years=(2022, 2022),
    folds=FoldRules(4, 100), clean=CleanRules(0.0, 0.75, 0.35, 1.0, 100, 0.05),
    search=SearchSpace(2, (10, 15), (10, 20), (0.2, 0.5)), dry_limit=30, dry_classifier=True,
    every_nth_day=3, warm_site_c=17, elevation_m=200,
)  # fmt: skip


def made_up_station(seed: int, days: int = 1100) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Weather, and soil that follows a simple store of water plus noise."""
    rng = np.random.default_rng(seed)
    day = pd.date_range("2020-01-01", periods=days)
    rain = np.where(rng.random(days) < 0.2, rng.gamma(1, 14, days), 0)
    season = np.sin(2 * np.pi * day.day_of_year.to_numpy() / 365)
    weather = pd.DataFrame(
        {"day": day, "rain_mm": rain, "tmin_c": 15 + 5 * season, "tmax_c": 28 + 6 * season,
         "humidity_pct": 60.0, "wind_ms": 1.5, "solar_mj": 18 + 5 * season,
         "station": f"S{seed}"}
    )  # fmt: skip
    f = build_features(weather.drop(columns="station").set_index("day").asfreq("D"), 30, 200)
    theta = 0.12 + 0.22 * f["bucket_25"].to_numpy() + rng.normal(0, 0.01, days)
    soil = pd.DataFrame(
        {"station": f"S{seed}", "day": day, "depth_cm": 5, "theta": theta, "soil_temp_c": 15.0}
    )
    return weather, soil


@pytest.fixture(scope="module")
def table():
    made = [made_up_station(i) for i in range(8)]
    places = pd.DataFrame(
        {"lat": [30.0 + 3 * i for i in range(8)], "lon": -90.0}, index=[f"S{i}" for i in range(8)]
    )
    readings = pd.concat([s for _, s in made])
    return build_table(readings, pd.concat([w for w, _ in made]), places, CONFIG)[0]


def test_each_cleaning_rule_is_counted():
    days = pd.date_range("2020-01-01", periods=300)
    theta = np.linspace(0.1, 0.4, 300)
    df = pd.DataFrame(
        {"station": "A", "depth_cm": 5, "day": days, "theta": theta, "soil_temp_c": 10.0}
    )
    df.loc[5, "theta"] = 0.9
    df.loc[9, "soil_temp_c"] = 0.5
    df.loc[100, "theta"] = 0.7
    flat = df.assign(station="B", theta=0.2, soil_temp_c=10.0)
    kept, removed = clean(pd.concat([df, flat]), CONFIG.clean)
    assert removed["impossible_value"] == 1 and removed["frozen_soil"] == 1
    assert removed["sudden_jump"] >= 1 and removed["series_too_weak"] == 300
    assert set(kept["station"]) == {"A"}


def test_target_ends_do_not_look_at_test_years():
    days = pd.to_datetime(["2020-01-01", "2020-01-02", "2021-01-01", "2022-06-01"])
    df = pd.DataFrame({"station": "A", "depth_cm": 5, "day": days, "theta": [0.1, 0.2, 0.3, 0.7]})
    out = wetness(df, (2011, 2021))
    assert out["wet_end"].iloc[0] < 0.31 and out["wetness"].iloc[-1] == 1


def test_near_stations_share_a_site_and_a_fold():
    places = pd.DataFrame(
        {"lat": [30, 30.3, 40, 45], "lon": [-90, -90, -90, -90]}, index=list("abcd")
    )
    sites = site_groups(places, 100)
    assert sites["a"] == sites["b"] and sites.nunique() == 3
    folds = site_folds(sites, 3, 0)
    assert folds["a"] == folds["b"]


def test_leaks_are_caught():
    day = pd.to_datetime(["2020-01-01"])
    a = pd.DataFrame({"site": [1], "day": day})
    later = pd.DataFrame({"site": [2], "day": day + timedelta(days=9)})
    check_no_leak(a, later)
    with pytest.raises(Leak):
        check_no_leak(a, later.assign(site=1))
    with pytest.raises(Leak):
        check_no_leak(later, a)


def test_the_whole_run_learns_repeats_and_packs(table, tmp_path):
    scores, depths = cli.train_all(table, CONFIG)
    all_sites = scores["5"]["all"]
    assert all_sites["error"] < all_sites["error_days_since_rain"]
    assert 0.6 < all_sites["range_coverage"] <= 1
    again, _ = cli.train_all(table, CONFIG)
    assert json.dumps(again) == json.dumps(scores)
    assert fingerprint(table) == fingerprint(table.copy())

    limits = {n: (float(table[n].min()), float(table[n].max())) for n in feature_names()}
    folder = tmp_path / "m"
    release.pack(folder, "t", "candidate", 200, limits, depths, "card")
    bundle = read_bundle(folder)
    rows = table[feature_names()].head(200).to_numpy(dtype="float32")
    ours = bundle.depths[0].forest.predict(rows)
    np.testing.assert_allclose(ours, depths[0]["forest"].predict(rows), atol=1e-6)
    dry = bundle.depths[0].dry_model
    truth = depths[0]["dry_model"]["forest"].predict_proba(rows)[:, 1]
    np.testing.assert_allclose(dry.forest.predict(rows), truth, atol=1e-6)


def test_nothing_is_learned_from_shuffled_targets(table):
    rng = np.random.default_rng(0)
    noise = table.assign(wetness=rng.permutation(table["wetness"].to_numpy()))
    tested, _ = evaluate.cross_test(noise, CONFIG)
    low, _ = evaluate.gain_range(tested, "balance", 0)
    assert low < 1


def test_a_failed_gate_blocks_signing(tmp_path):
    (tmp_path / release.CHECKSUMS).write_text("x")
    with pytest.raises(RuntimeError):
        release.sign(tmp_path, False, lambda b: b)
    release.sign(tmp_path, True, lambda b: b)
    assert (tmp_path / release.SIGNATURE).exists()


def test_missing_scores_fail_their_gate():
    results = check_gates({}, HERE / "gates.yaml")
    assert results and not any(r.passed for r in results)


def test_locked_test_opens_once(tmp_path):
    record = tmp_path / "opened.json"
    evaluate.open_locked_test("a", record)
    with pytest.raises(RuntimeError):
        evaluate.open_locked_test("a", record)


@pytest.mark.parametrize("command", [
    ["fetch", "noaa_crn"], ["table", "--config", "x"], ["fit", "--config", "x"], ["release", "x"],
])  # fmt: skip
def test_nothing_runs_without_approval(command, capsys):
    cli.main(command)
    assert "--approved" in capsys.readouterr().out


def test_the_shipped_config_is_valid():
    assert load_config(HERE / "configs/experiment-01-dry-classifier.yaml").search.trials == 40


def test_model_v01_loads_and_answers():
    bundle = read_bundle(HERE.parent / "models/v0.1")
    start = date(2024, 1, 1)
    days = [
        WeatherDay(start + timedelta(days=i), 20.0 if i % 9 == 0 else 0.0, 16, 30, 55, 1.5, 19, "t")
        for i in range(500)
    ]
    f = build_features(weather_frame(days), 21.2, bundle.elevation_m)
    assert [e.depth_cm for e in predict_depths(bundle, f)] == [5, 10, 20, 50, 100]
