from dataclasses import replace
from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest
from shapely.geometry import box
from soil_model.advice import ForecastDay, Quality
from soil_model.crops import check_crop_values, crop_factor
from soil_model.et0 import daily_et0, sky_radiation
from soil_model.features import build_features, feature_names, weather_frame
from soil_model.sowing import estimate_sowing
from soil_model.types import (
    BadInput,
    DepthEstimate,
    Irrigation,
    Label,
    Method,
    SceneValues,
    SoilLayer,
    UnsupportedCrop,
    WeatherDay,
)
from soil_model.water_balance import crop_balance, run_stores

from soil_model import advice, patches

# FAO-56 values for lentil: tables 11 (autumn sowing, arid region), 12 and 22.
LENTIL = {
    "kc_start": 0.4, "kc_middle": 1.10, "kc_end": 0.30,
    "stage_start_days": 25, "stage_development_days": 35,
    "stage_middle_days": 70, "stage_late_days": 40,
    "root_depth_m": 0.6, "dryness_fraction": 0.5,
}  # fmt: skip
CROP = check_crop_values("lentil", LENTIL)
TODAY = date(2026, 1, 20)
SOWN = date(2025, 11, 10)


def made_up_weather(days: int = 500, seed: int = 1) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    start = TODAY - timedelta(days=days - 1)
    return weather_frame(
        [
            WeatherDay(
                start + timedelta(days=i),
                float(rng.choice([0, 0, 0, 0, 12.0])), 14.0, 29.0, 55.0, 1.5, 18.0, "test",
            )
            for i in range(days)
        ]
    )  # fmt: skip


# Water demand


def test_et0_matches_fao56_example_18():
    """Brussels, 6 July: the book gives 3.9 mm. Sunshine hours are turned into 22.07 MJ there."""
    w = pd.DataFrame(
        {"tmax_c": 21.5, "tmin_c": 12.3, "wind_ms": 2.078, "solar_mj": 22.07,
         "humidity_pct": 100 * 1.409 / 1.997},
        index=pd.DatetimeIndex(["2025-07-06"]),
    )  # fmt: skip
    assert daily_et0(w, 50.8, 100).iloc[0] == pytest.approx(3.9, abs=0.1)


def test_sky_radiation_matches_fao56_example_8():
    """3 September at 20 degrees south: the book gives 32.2."""
    assert sky_radiation(pd.Series([246]), -20).iloc[0] == pytest.approx(32.2, abs=0.1)


# Water balance


def test_stores_stay_between_empty_and_full():
    rng = np.random.default_rng(0)
    level = run_stores(rng.gamma(0.2, 30, 800), rng.uniform(0, 9, 800), (10, 350))
    assert level.min() >= 0 and level.max() <= 1


def test_stores_refuse_a_missing_day():
    with pytest.raises(BadInput):
        run_stores(np.array([1, np.nan]), np.array([1.0, 1.0]), (10,))


def test_no_water_appears_or_disappears():
    rng = np.random.default_rng(3)
    days = [
        (SOWN + timedelta(days=i), float(r), float(e))
        for i, (r, e) in enumerate(
            zip(rng.gamma(0.2, 40, 150), rng.uniform(0, 8, 150), strict=True)
        )
    ]
    before = 30.0
    for d in crop_balance(days, CROP, SOWN, 84.0, before):
        change = before - d.depletion_mm
        assert change == pytest.approx(d.water_in_mm - d.crop_use_mm - d.drainage_mm, abs=0.01)
        assert 0 <= d.depletion_mm <= 84.0
        before = d.depletion_mm


# Crops


@pytest.mark.parametrize("gap", sorted(LENTIL))
def test_a_crop_with_any_gap_is_refused(gap):
    with pytest.raises(UnsupportedCrop, match=gap):
        check_crop_values("x", {k: v for k, v in LENTIL.items() if k != gap})


def test_an_impossible_value_is_refused():
    with pytest.raises(UnsupportedCrop):
        check_crop_values("x", LENTIL | {"kc_middle": 11.0})


@pytest.mark.parametrize(
    ("age", "expected"), [(0, 0.4), (25, 0.4), (60, 1.1), (130, 1.1), (170, 0.3), (400, 0.3)]
)
def test_crop_factor_follows_the_calendar(age, expected):
    assert crop_factor(CROP, SOWN, SOWN + timedelta(days=age)) == pytest.approx(expected)


# Features


def test_feature_columns_and_no_gaps():
    f = build_features(made_up_weather(), 21.2, 200)
    assert list(f.columns) == feature_names()
    assert not f.iloc[-1].isna().any()


def test_the_future_does_not_change_today():
    w = made_up_weather()
    changed = w.copy()
    changed.iloc[-1, changed.columns.get_loc("rain_mm")] = 90
    a, b = build_features(w, 21.2, 200), build_features(changed, 21.2, 200)
    pd.testing.assert_frame_equal(a.iloc[:-1], b.iloc[:-1])
    assert not a.iloc[-1].equals(b.iloc[-1])


def test_missing_rain_is_an_error_not_a_dry_day():
    w = made_up_weather()
    w.iloc[-3, w.columns.get_loc("rain_mm")] = np.nan
    with pytest.raises(BadInput):
        build_features(w, 21.2, 200)


def test_irrigation_counts_as_water():
    w = made_up_weather()
    water = [Irrigation(TODAY, 40), Irrigation(TODAY, None)]
    dry, wet = build_features(w, 21.2, 200), build_features(w, 21.2, 200, water)
    assert wet["rain_3"].iloc[-1] - dry["rain_3"].iloc[-1] == pytest.approx(40)


# Patches

FIELD = box(77.100, 21.200, 77.104, 21.203)


def test_cells_cover_the_field():
    grid = patches.make_cells(FIELD)
    assert grid.inside.sum() * 400 == pytest.approx(grid.boundary.area, rel=0.08)


def scene_with_a_dry_corner(grid):
    band = np.random.default_rng(0).normal(0.2, 0.01, grid.inside.shape)
    band[:6, :6] = 0.05
    return SceneValues(TODAY, "sentinel-2", None, {"ndmi": band})


def test_dry_corner_is_found_and_the_average_is_kept():
    grid = patches.make_cells(FIELD)
    diff = patches.cell_difference(grid, [scene_with_a_dry_corner(grid)])
    points = patches.adjust_cells(grid, diff)
    assert np.nanmean(points) == pytest.approx(0, abs=0.01)
    assert np.nanmax(np.abs(points)) <= patches.LIMIT_POINTS + 1e-9
    found = patches.join_patches(grid, points)
    assert found[0].label == "drier"
    corner = patches.project(grid.cell(3, 3).centroid, grid.epsg, 4326)
    assert found[0].shape.contains(corner)
    for i, a in enumerate(found):
        assert a.area_ha >= 0.1
        for b in found[i + 1 :]:
            assert a.shape.intersection(b.shape).area < 1e-12


def test_a_cloudy_image_gives_no_patches():
    grid = patches.make_cells(FIELD)
    cloudy = SceneValues(TODAY, "sentinel-2", None, {"ndmi": np.full(grid.inside.shape, np.nan)})
    assert patches.cell_difference(grid, [cloudy]) is None


# Sowing


def test_sowing_is_found_inside_the_usual_period():
    seen = [(date(2025, 11, d), v) for d, v in ((1, 0.18), (11, 0.17), (21, 0.19), (28, 0.30))]
    seen.append((date(2025, 12, 8), 0.42))
    period = (date(2025, 10, 15), date(2025, 11, 30))
    first, last = estimate_sowing(period, seen)
    assert period[0] <= first <= date(2025, 11, 12) <= last <= period[1]


def test_no_greening_gives_no_date():
    flat = [(date(2025, 11, d), 0.18) for d in (1, 11, 21)]
    assert estimate_sowing((date(2025, 10, 15), date(2025, 11, 30)), flat) is None


# Advice

SOIL = [SoilLayer(0, 100, 0.34, 0.20, "test")]


def depths(low, mid, high):
    return [DepthEstimate(d, mid, low, high, 0.5, Method.MODEL) for d in (5, 10, 20, 50, 100)]


def week(rain=0.0, et0=4.0):
    return [ForecastDay(TODAY + timedelta(days=i), rain, et0) for i in range(1, 8)]


def ask(estimates, forecast=None, quality=None, sowing=(SOWN, SOWN)):
    quality = quality or Quality(weather_age_days=1)
    return advice.advise(estimates, forecast or week(), CROP, sowing, SOIL, quality, TODAY)


def test_dry_soil_is_urgent_and_wet_soil_is_fine():
    dry = ask(depths(5, 15, 30))
    assert dry.label is Label.URGENT and dry.first_day == TODAY
    wet = ask(depths(90, 96, 100), week(rain=8, et0=2))
    assert wet.label is Label.FINE and wet.first_day is None


def test_chance_never_falls_without_water():
    for middle in (30, 55, 80):
        chances = ask(depths(middle - 20, middle, middle + 20)).chances
        assert list(chances) == sorted(chances)


def test_a_day_is_given_for_soil_that_dries_soon():
    result = ask(depths(56, 62, 68), week(et0=6))
    assert result.label is Label.SOON
    assert TODAY < result.first_day <= result.last_day <= TODAY + timedelta(days=7)


@pytest.mark.parametrize(
    ("chances", "label"),
    [
        ([0.70] + [0.7] * 7, Label.URGENT),
        ([0.69] + [0.70] * 7, Label.SOON),
        ([0.1] * 6 + [0.9, 0.9], Label.FINE),
        ([0.1] * 5 + [0.30] + [0.9] * 2, Label.WATCH),
        ([0.29] * 8, Label.FINE),
    ],
)
def test_label_limits(chances, label):
    assert advice.choose_label(chances, Quality(0), 40) is label


@pytest.mark.parametrize(
    ("quality", "width", "code"),
    [
        (Quality(4), 40, "old_weather"),
        (Quality(0), 76, "range_too_wide"),
        (Quality(0, outside_training=4), 40, "outside_training"),
    ],
)
def test_not_sure_wins(quality, width, code):
    assert advice.choose_label([1.0] * 8, quality, width) is Label.NOT_SURE
    assert [r.code for r in advice.blocking_reasons(quality, width)] == [code]


def test_the_100_cm_estimate_is_ignored():
    mixed = depths(40, 50, 60)
    mixed[-1] = replace(mixed[-1], low=0, estimate=0, high=0)
    assert advice.root_zone(mixed, 100) == pytest.approx((40, 50, 60))
