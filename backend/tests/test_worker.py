"""The worker from a waiting job to a saved result, with the shipped model files."""

from __future__ import annotations

import shutil
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import httpx
import numpy as np
import pytest
from conftest import MODEL, FixedClock, ListQueue, World
from kshetra.adapters.db.work import SqlDatabase
from kshetra.adapters.local.files_queue import FolderFiles
from kshetra.adapters.local.made_up import MadeUpImages, MadeUpWeather
from kshetra.adapters.nothing import NoSearch
from kshetra.domain.errors import ModelRefused, SourceDown
from kshetra.domain.types import SourcePage
from kshetra.worker.inputs import InputLoader
from kshetra.worker.jobs import RetryLater, Worker
from kshetra.worker.model_files import load_model, verify_model
from kshetra.worker.sources import call_source
from soil_model.artifact import ModelBundle
from soil_model.patches import CellGrid
from soil_model.types import SceneValues, WeatherDay
from sqlalchemy import Engine, text

FULL = {
    "kc_start": 0.4, "kc_middle": 1.0, "kc_end": 0.35, "stage_start_days": 20,
    "stage_development_days": 30, "stage_middle_days": 40, "stage_late_days": 20,
    "root_depth_m": 0.6, "dryness_fraction": 0.5,
}  # fmt: skip


@pytest.fixture(scope="session")
def bundle() -> ModelBundle:
    return load_model(MODEL, None, allow_unsigned=True)


class BrokenWeather(MadeUpWeather):
    def history(self, lat: float, lon: float, first: date, last: date) -> list[WeatherDay]:
        raise httpx.ConnectError("down")


class Pages:
    def __init__(self) -> None:
        self.asked: list[str] = []

    def search(self, query: str) -> list[SourcePage]:
        self.asked.append(query)
        return [SourcePage("A page", "https://www.fao.org/a", "text")]


class Workshop:
    def __init__(
        self, db: SqlDatabase, queue: ListQueue, clock: FixedClock, folder: Path, b: ModelBundle
    ) -> None:
        self.db, self.queue, self.clock, self.bundle = db, queue, clock, b
        self.files = FolderFiles(folder / "files")

    def worker(self, weather: Any = None, images: Any = None, search: Any = None) -> Worker:
        loader = InputLoader(
            self.db,
            self.files,
            self.clock,
            weather or MadeUpWeather(self.clock),
            images or MadeUpImages(self.clock),
        )
        return Worker(self.db, self.queue, loader, search or NoSearch(), self.bundle)


@pytest.fixture
def workshop(
    worker_db: SqlDatabase, queue: ListQueue, clock: FixedClock, tmp_path: Path, bundle: ModelBundle
) -> Workshop:
    return Workshop(worker_db, queue, clock, tmp_path, bundle)


def approve_chickpea(owner: Engine) -> None:
    with owner.begin() as connection:
        for key, number in FULL.items():
            connection.execute(
                text(
                    "INSERT INTO crop_values (crop_id, version, key, number, source_url,"
                    " approved_at) SELECT id, 9, :k, :n, 'https://www.fao.org/x', now()"
                    " FROM crops WHERE name = 'chickpea'"
                ),
                {"k": key, "n": number},
            )


def test_a_job_becomes_a_result(world: World, workshop: Workshop, owner: Engine) -> None:
    approve_chickpea(owner)
    farmer = world.person()
    sown = str(date.today() - timedelta(days=50))
    field_id = farmer.new_field(sowing_earliest=sown, sowing_latest=sown)
    path = f"/fields/{field_id}"
    job = farmer.call("POST", f"{path}/predictions").json()["id"]
    workshop.worker().run_job(workshop.queue.sent[0])
    assert farmer.call("GET", f"/jobs/{job}").json()["status"] == "done"
    result = farmer.call("GET", f"{path}/predictions/latest").json()
    assert result["test_data"] is True
    assert result["experimental"] is True
    assert result["old"] is False
    assert [d["depth_cm"] for d in result["depths"]] == [5, 10, 20, 50, 100]
    assert all(0 <= d["low"] <= d["estimate"] <= d["high"] <= 100 for d in result["depths"])
    assert {p["label"] for p in result["patches"]} >= {"drier", "wetter"}
    assert result["label"] in {"urgent", "soon", "watch", "fine", "not_sure"}
    assert result["reasons"]

    workshop.worker().run_job(workshop.queue.sent[0])  # delivered twice: nothing happens
    with owner.connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM predictions")).scalar() == 1
        assert connection.execute(text("SELECT attempts FROM jobs")).scalar() == 1

    workshop.clock.at = workshop.clock.now() + timedelta(days=4)
    with owner.begin() as connection:  # keep the session alive on the later day
        connection.execute(text("UPDATE sessions SET last_used_at = now()"))
    assert farmer.call("GET", f"{path}/predictions/latest").json()["old"] is True


def reasons(world: World, workshop: Workshop, **field: Any) -> list[str]:
    farmer = world.person()
    field_id = farmer.new_field(**field)
    farmer.call("POST", f"/fields/{field_id}/predictions")
    workshop.worker().run_job(workshop.queue.sent[-1])
    result = farmer.call("GET", f"/fields/{field_id}/predictions/latest").json()
    assert result["label"] == "not_sure"
    assert (result["first_day"], len(result["depths"])) == (None, 5)
    return [r["code"] for r in result["reasons"]]


def test_no_advice_without_checked_values_or_a_date(
    world: World, workshop: Workshop, owner: Engine
) -> None:
    assert reasons(world, workshop) == ["crop_not_checked"]
    approve_chickpea(owner)
    assert reasons(world, workshop) == ["sowing_unknown"]
    old = str(date.today() - timedelta(days=200))
    assert reasons(world, workshop, sowing_earliest=old, sowing_latest=old) == ["season_over"]


def test_a_failed_job_is_tried_three_times(
    world: World, workshop: Workshop, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("time.sleep", lambda _s: None)
    monkeypatch.setattr("kshetra.worker.sources.call_source.__defaults__", (lambda _s: None,))
    farmer = world.person()
    job = farmer.call("POST", f"/fields/{farmer.new_field()}/predictions").json()["id"]
    worker = workshop.worker(weather=BrokenWeather(workshop.clock))
    for _ in range(2):
        with pytest.raises(RetryLater):
            worker.run_job(workshop.queue.sent[0])
        assert farmer.call("GET", f"/jobs/{job}").json()["status"] == "queued"
    worker.run_job(workshop.queue.sent[0])
    ended = farmer.call("GET", f"/jobs/{job}").json()
    assert (ended["status"], ended["error_code"]) == ("failed", "source_down")


def test_a_kept_forecast_is_used_when_the_service_is_down(world: World, workshop: Workshop) -> None:
    class Counting(MadeUpWeather):
        name, asked, down = "counting", 0, False

        def recent_and_forecast(self, lat: float, lon: float) -> list[WeatherDay]:
            self.asked += 1
            if self.down:
                raise httpx.ConnectError("down")
            return super().recent_and_forecast(lat, lon)

    weather, clock = Counting(workshop.clock), workshop.clock
    loader = InputLoader(workshop.db, workshop.files, clock, weather, MadeUpImages(clock))
    field = loader.load_field(UUID(world.person().new_field()))
    clock.at = start = datetime(2026, 12, 25, 6, tzinfo=UTC)
    first = loader.get_weather(field)
    assert loader.get_weather(field) == first and weather.asked == 1
    clock.at = start + timedelta(hours=4)
    loader.get_weather(field)
    assert weather.asked == 2

    weather.down = True
    clock.at = start + timedelta(days=2)
    late = loader.get_weather(field)
    assert late.observed_until == date(2026, 12, 24)
    assert late.days[-1].day == date(2027, 1, 3)
    clock.at = start + timedelta(days=3)
    with pytest.raises(SourceDown):
        loader.get_weather(field)


def test_results_still_come_without_images(world: World, workshop: Workshop) -> None:
    class NoAnswer(MadeUpImages):
        def find(self, *_: Any) -> Any:
            raise httpx.HTTPStatusError(
                "x", request=httpx.Request("GET", "http://x"), response=httpx.Response(403)
            )

    farmer = world.person()
    field_id = farmer.new_field()
    farmer.call("POST", f"/fields/{field_id}/predictions")
    workshop.worker(images=NoAnswer(workshop.clock)).run_job(workshop.queue.sent[0])
    result = farmer.call("GET", f"/fields/{field_id}/predictions/latest").json()
    assert (result["patches"], result["image_day"]) == ([], None)


def test_a_source_rests_after_five_failures(worker_db: SqlDatabase) -> None:
    calls = []

    def fail() -> None:
        calls.append(1)
        raise httpx.ConnectError("down")

    for _ in range(7):
        with pytest.raises(SourceDown):
            call_source(worker_db, "x", fail, sleep=lambda _s: None)
    assert len(calls) == 5 * 3


def test_crop_search_saves_pages_and_never_numbers(
    world: World, workshop: Workshop, owner: Engine
) -> None:
    farmer, search = world.person(), Pages()
    farmer.new_field(crop="Dragonfruit", name="Secret farm name", state="Bihar")
    workshop.worker(search=search).run_job(workshop.queue.sent[0])
    assert len(search.asked) == 3
    assert not any("secret" in q.lower() or "80.2" in q for q in search.asked)
    with owner.connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM crop_sources")).scalar() == 1
        values = "SELECT count(*) FROM crop_values v JOIN crops c ON c.id = v.crop_id"
        found = connection.execute(text(f"{values} WHERE c.name = 'dragonfruit'")).scalar()
        assert found == 0


def test_sowing_is_estimated_from_images_and_kept_apart(
    world: World, workshop: Workshop, owner: Engine
) -> None:
    today = date.today()
    first = today - timedelta(days=80)

    class Greening(MadeUpImages):
        def find(self, _b: Any, start: date, last: date) -> list[tuple[str, date, str]]:
            days = [today - timedelta(days=n) for n in range(0, 90, 10)]
            return [("sentinel-2", d, "") for d in days if start <= d <= last]

        def fetch(self, satellite: str, day: date, _d: str, grid: CellGrid) -> SceneValues:
            ndvi = 0.2 if day < today - timedelta(days=45) else 0.5
            shape = (grid.rows, grid.cols)
            bands = {"ndmi": np.full(shape, 0.1), "ndvi": np.full(shape, ndvi)}
            return SceneValues(day, satellite, None, bands)

    with owner.begin() as connection:
        last = today - timedelta(days=40)
        connection.execute(
            text(
                "INSERT INTO crop_periods (crop_id, state, first_month, first_day, last_month,"
                " last_day, source_url, approved_at) SELECT id, 'Bihar', :fm, :fd, :lm, :ld,"
                " 'https://x.in', now() FROM crops WHERE name = 'chickpea'"
            ),
            {
                "fm": first.month,
                "fd": min(first.day, 28),
                "lm": last.month,
                "ld": min(last.day, 28),
            },
        )
    farmer = world.person()
    field_id = farmer.new_field(state="Bihar")
    farmer.call("POST", f"/fields/{field_id}/predictions")
    workshop.worker(images=Greening(workshop.clock)).run_job(workshop.queue.sent[0])
    field = farmer.call("GET", f"/fields/{field_id}").json()
    assert field["season"]["sowing_source"] == "estimate"
    assert field["ask_sowing"] is True
    assert field["season"]["sowing_earliest"] >= str(first - timedelta(days=3))


def test_the_daily_plan_can_run_twice(
    world: World, workshop: Workshop, queue: ListQueue, owner: Engine
) -> None:
    farmer = world.person()
    farmer.new_field()
    farmer.new_field(name="Second")
    assert workshop.worker().plan_daily() == 2
    assert workshop.worker().plan_daily() == 0
    with owner.begin() as connection:
        old = "UPDATE jobs SET created_at = now() - interval '1 hour'"
        connection.execute(text(old))
    assert workshop.worker().plan_daily() == 2  # lost messages are sent again
    assert len(set(queue.sent)) == 2


def test_changed_or_unsigned_model_files_are_refused(tmp_path: Path) -> None:
    copy = tmp_path / "model"
    shutil.copytree(MODEL, copy)
    verify_model(copy, None, allow_unsigned=True)
    with pytest.raises(ModelRefused):
        verify_model(copy, None, allow_unsigned=False)
    (copy / "SHA256SUMS.sig").write_text("c2lnbmVk")
    verify_model(copy, lambda _m, s: s == b"signed", allow_unsigned=False)
    with pytest.raises(ModelRefused):
        verify_model(copy, lambda _m, _s: False, allow_unsigned=True)
    (copy / "SHA256SUMS.sig").unlink()
    (copy / "extra.txt").write_text("x")
    with pytest.raises(ModelRefused):
        verify_model(copy, None, allow_unsigned=True)
    (copy / "extra.txt").unlink()
    (copy / "model.json").write_text("{}")
    with pytest.raises(ModelRefused):
        verify_model(copy, None, allow_unsigned=True)
