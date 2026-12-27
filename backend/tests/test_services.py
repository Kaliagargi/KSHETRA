import json
from datetime import date, timedelta

import httpx
import pytest
from conftest import STORY, leaf_photo
from sqlalchemy import select, update

from app import decision, worker
from app.config import settings
from app.db import SessionLocal
from app.extract import extract
from app.models import Job, ModelOutput, Observation, now
from app.providers import gemini, imagecheck, satellite, weather


@pytest.mark.parametrize("words, expected", [
    ("નવા પાન વળી ગયા છે, દસ દિવસથી. થોડા છોડ પર છે",
     {"onset": "1_to_2_weeks", "affected_parts": ["new_leaves"], "spread": "few_plants"}),
    ("૩ અઠવાડિયા થી આખા ખેતર માં", {"onset": "over_2_weeks", "spread": "most_field"}),
    ("दो दिन से नई पत्तियां मुड़ रही हैं। स्प्रे किया था",
     {"onset": "under_3_days", "affected_parts": ["new_leaves"], "prior_actions": ["sprayed"]}),
    ("New leaves curling for one week. I sprayed 2 days ago", {
        "onset": "3_to_7_days", "affected_parts": ["new_leaves"], "prior_actions": ["sprayed"]}),
    ("I have not sprayed", {}), ("દવા છાંટી નથી", {}), ("I will spray in 2 days", {}), ("hello", {}),
])
def test_reading_the_growers_words(words, expected):
    assert extract(words) == expected


def test_typed_words_never_overwrite_a_chosen_answer(grower):
    g = grower()
    case = g.case()
    g.say(case, spread="one_plant")
    got = g.say(case, story_text="whole field for 10 days")["answers"]
    assert got["spread"] == "one_plant" and got["onset"] == "1_to_2_weeks"


def test_rules_never_name_a_cause_and_defer_when_unsure():
    photo = {"view": "leaf_top", "status": "stored", "sharing": "cleared", "quality": {"problems": []}}
    under = photo | {"view": "leaf_under"}
    assert decision.decide({}, [], {})["referral"] == "deferred"
    calm = decision.decide(STORY, [photo, under], {})
    assert (calm["referral"], calm["next_step"], calm["cause"]) == ("no_referral", "send_for_review", "unresolved")
    assert decision.decide(STORY, [photo], {})["next_step"] == "add_underside"
    assert decision.decide(STORY | {"skip_leaf_under": "no_time"}, [photo], {})["next_step"] == "send_for_review"
    risky = decision.decide(STORY | {"prior_actions": ["sprayed"], "purchase_intent": "yes"}, [photo], {})
    assert (risky["referral"], risky["next_step"]) == ("refer", "ask_inspection")


def test_dark_and_blurry_photos_are_noticed():
    assert imagecheck.check(leaf_photo())["problems"] == []
    assert "blurry" in imagecheck.check(leaf_photo(blur=True))["problems"]
    assert "too_dark" in imagecheck.check(leaf_photo(colour=(8, 14, 6)))["problems"]


GOOD = {"observations": [{"finding": "upward_curl", "photo": "leaf_top_1"}], "missing": ["underside_signs"],
        "question": "curl_direction"}


@pytest.mark.parametrize("change", [
    {"observations": [{"finding": "thrips", "photo": "leaf_top_1"}]},
    {"observations": [{"finding": "upward_curl", "photo": "leaf_top_9"}]},
    {"question": "Spray imidacloprid?"}, {"advice": "spray"}, {"missing": ["dose"]}, {"observations": "none"}])
def test_gemini_reply_outside_the_lists_is_refused(change):
    gemini.check_reply(GOOD, {"leaf_top_1"}, ["curl_direction"])
    with pytest.raises(gemini.GeminiError):
        gemini.check_reply(GOOD | change, {"leaf_top_1"}, ["curl_direction"])


@pytest.fixture
def gemini_on(monkeypatch):
    monkeypatch.setattr(settings, "gemini_enabled", True)
    monkeypatch.setattr(settings, "gemini_api_key", "test-key")
    sent = []

    def answer_with(reply):
        def post(url, **kw):
            sent.append(kw["json"])
            if isinstance(reply, Exception):
                raise reply
            return httpx.Response(200, request=httpx.Request("POST", url), json={
                "candidates": [{"content": {"parts": [{"text": json.dumps(reply)}]}}]})
        monkeypatch.setattr(httpx, "post", post)
        return sent
    return answer_with


def test_gemini_only_with_permission_and_without_personal_details(grower, work, gemini_on):
    sent = gemini_on(GOOD)
    g = grower()
    no, yes = g.case(), g.case(consents=["external_processing"])
    for case in (no, yes):
        g.say(case, **STORY, story_text="Ramesh from Umreth")
        g.upload(case, leaf_photo())
        work()
    assert g.ok("POST", f"/cases/{no['id']}/clarify") == {"question": "underside_signs", "chosen_by": "rules"}
    assert sent == []
    assert g.ok("POST", f"/cases/{yes['id']}/clarify") == {"question": "curl_direction", "chosen_by": "gemini"}
    text = json.dumps([p for p in sent[0]["contents"][0]["parts"] if "text" in p])
    assert len(sent[0]["contents"][0]["parts"]) == 3
    for private in ("Ramesh", "Umreth", "Anand", yes["code"], yes["id"], yes["visit_date"]):
        assert private not in text


@pytest.mark.parametrize("reply", [httpx.ReadTimeout("slow"), GOOD | {"question": "Spray now"}])
def test_gemini_trouble_falls_back_to_the_rules(grower, gemini_on, reply):
    gemini_on(reply)
    g = grower()
    case = g.case(consents=["external_processing"])
    g.say(case, **STORY)
    assert g.ok("POST", f"/cases/{case['id']}/clarify")["chosen_by"] == "rules"
    with SessionLocal() as db:
        assert "failed" in db.scalar(select(ModelOutput)).output
    assert g.ok("POST", f"/cases/{case['id']}/submit")["status"] == "submitted"


def test_transcript_fills_gaps_and_is_marked(grower, work, gemini_on):
    gemini_on({"transcript": "દસ દિવસથી નવા પાન વળે છે"})
    g = grower()
    case = g.case(consents=["external_processing"])
    g.say(case, onset="under_3_days")
    g.upload(case, b"\x1aE\xdf\xa3" + b"0" * 2000, "voice")
    work()
    got = g.ok("GET", f"/cases/{case['id']}")["answers"]
    assert got["onset"] == "under_3_days" and got["affected_parts"] == ["new_leaves"]
    with SessionLocal() as db:
        assert db.scalar(select(Observation.source).where(Observation.field == "story_text")) == "transcribed"


def test_a_failing_weather_service_never_blocks_a_report(grower, staff, monkeypatch):
    monkeypatch.setattr(settings, "weather_enabled", True)

    def broken(*a, **k):
        raise httpx.ConnectError("down")
    monkeypatch.setattr(weather, "fetch", broken)
    g, r = grower(), staff()
    case = g.case(consents=["field_data"])
    g.ok("POST", f"/cases/{case['id']}/submit")
    for _ in range(worker.MAX_ATTEMPTS):
        with SessionLocal() as db:
            db.execute(update(Job).values(run_after=now() - timedelta(seconds=1)))
            db.commit()
            assert worker.run_one(db)
    seen = r.ok("GET", f"/cases/{case['id']}")
    assert seen["context"]["weather"]["reason"] == "service_failed"
    assert seen["context"]["satellite"]["reason"] == "switched_off"


def test_permission_taken_back_while_a_job_runs(grower, monkeypatch):
    monkeypatch.setattr(settings, "weather_enabled", True)
    g = grower()
    case = g.case(consents=["field_data"])
    g.ok("POST", f"/cases/{case['id']}/submit")

    def slow(*a, **k):
        g.ok("POST", f"/cases/{case['id']}/withdraw", json={"permissions": ["field_data"]})
        return {"usable": True}
    monkeypatch.setattr(weather, "fetch", slow)
    with SessionLocal() as db:
        worker.run_one(db)
        job = db.scalar(select(Job), execution_options={"populate_existing": True})
        assert job.status == "cancelled" and job.result is None


def test_weather_summary(monkeypatch):
    visit = now().date()
    days = [(visit - timedelta(days=14 - i)).isoformat() for i in range(14)]

    def get(url, **kw):
        assert kw["params"]["end_date"] == days[-1]
        return httpx.Response(200, request=httpx.Request("GET", url), json={"daily": {
            "time": days, "temperature_2m_max": [30.0] * 14, "temperature_2m_min": [15.0] * 14,
            "relative_humidity_2m_mean": [50] * 14, "precipitation_sum": [0.5] * 13 + [None]}})
    monkeypatch.setattr(httpx, "get", get)
    w = weather.fetch(22.5, 72.9, "district_centre", visit)
    assert (w["usable"], w["days_with_data"], w["rain_total_mm"], w["mean_max_c"]) == (True, 13, 6.5, 30.0)


PLOT = {"type": "Polygon", "coordinates": [[[72.95, 22.55], [72.952, 22.55], [72.952, 22.552], [72.95, 22.552],
                                           [72.95, 22.55]]]}


def readings(monkeypatch, by_age):
    visit = date(2026, 12, 20)
    monkeypatch.setattr(satellite, "scenes", lambda *a: [(visit - timedelta(days=d), str(d)) for d in sorted(by_age)])
    monkeypatch.setattr(satellite, "reading", lambda path, day, geom, client: {"date": day.isoformat(),
                                                                               **by_age[int(path)]})
    return visit


def test_satellite_is_held_back_or_compared(monkeypatch):
    clear, cloudy = {"usable": True, "ndvi": 0.5}, {"usable": False, "reason": "cloudy"}
    visit = readings(monkeypatch, {2: cloudy, 18: clear})
    assert satellite.fetch(PLOT, visit, None)["reason"] == "no_recent_clear_picture"
    visit = readings(monkeypatch, {2: cloudy, 5: clear, 20: clear | {"ndvi": 0.6}})
    got = satellite.fetch(PLOT, visit, visit - timedelta(days=80))
    assert got["change"] == -0.1 and got["earlier"]["crop_age_days"] == 60
    assert satellite.fetch(PLOT, visit, None)["no_comparison"] == "planting_date_unknown"
    assert satellite.fetch(PLOT, visit, visit - timedelta(days=30))["no_comparison"] == "crop_age_differs"
