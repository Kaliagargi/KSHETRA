import io
import json
import uuid
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest
from conftest import REVIEW, STORY, leaf_photo
from PIL import Image
from sqlalchemy import select, update

from app.db import SessionLocal
from app.models import Case, FieldBoundary, FollowUp, Media, now
from app.storage import store

SQUARE = [[72.95, 22.55], [72.952, 22.55], [72.952, 22.552], [72.95, 22.552]]


def missing(case):
    return {m["item"]: m["reason"] for m in case["missing"]}


def test_essential_failure_everything_off_and_a_broken_connection(grower, staff, work):
    """Blueprint: no Gemini, no location, no satellite, two photos over an interrupted connection."""
    g, r = grower(), staff()
    plot, cid = g.plot(), str(uuid.uuid4())
    body = {"client_id": cid, "plot_id": plot["id"], "language": "gu", "consents": {"case_handling": True}}
    # The phone never saw the first two answers, so it asks again.
    case = [g.ok("POST", "/cases", json=body) for _ in range(3)][-1]
    g.say(case, onset="unknown", plan_next="spray", purchase_intent="yes")

    for view, seed in (("leaf_top", 1), ("whole_plant", 2)):
        data, mid = leaf_photo(seed), str(uuid.uuid4())
        assert len(data) > 300_000  # more than one piece
        m = g.announce(case, data, view, mid)
        g.ok("PUT", f"/media/{m['id']}/chunks/0", content=data[:m["chunk_size"]])
        # The connection drops here. The phone starts over with the same file ID and carries on.
        again = g.announce(case, data, view, mid)
        assert again["id"] == m["id"] and again["received"] == m["chunk_size"]
        assert g.upload(case, data, view, client_id=mid)["status"] == "stored"
        assert g.upload(case, data, view, client_id=mid)["id"] == m["id"]

    codes = {g.ok("POST", f"/cases/{case['id']}/submit")["code"] for _ in range(3)}
    assert codes == {case["code"]}
    work()

    queue = r.ok("GET", "/cases")
    assert [c["code"] for c in queue] == [case["code"]]
    seen = r.ok("GET", f"/cases/{case['id']}")
    assert sorted(m["view"] for m in seen["media"]) == ["leaf_top", "whole_plant"]
    assert missing(seen) == {
        "photo_leaf_under": "not_taken", "onset": "farmer_unsure", "affected_parts": "not_answered",
        "spread": "not_answered", "prior_actions": "not_answered", "field_boundary": "no_permission",
        "weather": "no_permission", "satellite": "no_permission"}
    assert [t["event"] for t in seen["transitions"]].count("submitted") == 1


def test_the_same_case_sent_twice_at_the_same_moment(grower):
    g = grower()
    plot = g.plot()
    body = {"client_id": str(uuid.uuid4()), "plot_id": plot["id"], "language": "gu",
            "consents": {"case_handling": True}}
    with ThreadPoolExecutor(6) as pool:
        ids = set(pool.map(lambda _: g.ok("POST", "/cases", json=body)["id"], range(6)))
        assert len(ids) == 1
        list(pool.map(lambda _: g.ok("POST", f"/cases/{next(iter(ids))}/submit"), range(6)))
    seen = g.ok("GET", f"/cases/{next(iter(ids))}")
    assert [t["event"] for t in seen["transitions"]] == ["created", "submitted"]


def test_nobody_else_can_open_a_case(grower, staff):
    g, other, assigned = grower(), grower(), staff()
    case = g.case()
    m = g.upload(case, leaf_photo())
    assigned.fails(404, "case_not_found", "GET", f"/cases/{case['id']}")  # still a draft
    g.ok("POST", f"/cases/{case['id']}/submit")
    late = staff()  # joined after the case was handed out
    for person in (other, late):
        person.fails(404, "case_not_found", "GET", f"/cases/{case['id']}")
        person.fails(404, "case_not_found", "GET", f"/media/{m['id']}/content")
        assert person.ok("GET", "/cases") == []
    other.fails(404, "case_not_found", "POST", f"/cases/{case['id']}/withdraw", json={"permissions": ["training"]})
    other.fails(404, "plot_not_found", "DELETE", f"/plots/{case['plot_id']}/boundary")
    g.fails(403, "not_allowed", "POST", "/exports", json={"purpose": "training"})
    assigned.fails(403, "not_allowed", "POST", "/exports", json={"purpose": "training"})
    assert assigned.ok("GET", f"/cases/{case['id']}")["code"] == case["code"]


def test_reviewer_answers_before_seeing_any_suggestion(grower, staff, work):
    g, r = grower(), staff()
    case = g.case()
    g.say(case, **STORY | {"prior_actions": ["sprayed"], "plan_next": "spray"})
    g.upload(case, leaf_photo())
    g.ok("POST", f"/cases/{case['id']}/submit")
    work()
    before = r.ok("GET", f"/cases/{case['id']}")
    assert before["suggestions"] is None and before["suggestions_hidden"] and before["reviews"] == []
    assert "repeat_spray_planned" not in json.dumps(before)
    after = r.ok("POST", f"/cases/{case['id']}/reviews", json=REVIEW)
    assert after["suggestions"][-1]["output"]["referral"] == "refer"
    assert after["reviews"][0]["provisional"] is True and after["reviews"][0]["saw_suggestions_before"] is False
    assert after["status"] == "assessed"
    # A second save cannot change the first opinion.
    again = r.ok("POST", f"/cases/{case['id']}/reviews", json=REVIEW | {"causes": ["mites"]})
    assert [x["causes"] for x in again["reviews"]] == [["thrips"]]
    assert g.ok("GET", f"/cases/{case['id']}")["reviews"][0]["next_step"] == "Ask for a field visit"


def test_disagreement_keeps_both_opinions_and_stays_open(grower, staff):
    g, a, curator = grower(), staff(), staff("curator")
    case = g.case()
    g.ok("POST", f"/cases/{case['id']}/submit")
    b = staff(speciality="plant pathology")
    b_id = next(x["id"] for x in curator.ok("GET", "/reviewers") if x["code"] == b.info["user"]["code"])
    curator.ok("POST", f"/cases/{case['id']}/assign", json={"reviewer_id": b_id})
    a.ok("POST", f"/cases/{case['id']}/reviews", json=REVIEW)
    assert b.ok("GET", f"/cases/{case['id']}")["reviews"] == []  # the second specialist works blind too
    done = b.ok("POST", f"/cases/{case['id']}/reviews", json=REVIEW | {"causes": ["suspected_virus"]})
    assert done["status"] == "submitted" and done["reviews_differ"] and len(done["reviews"]) == 2
    closed = curator.ok("POST", f"/cases/{case['id']}/close-unresolved", json={"note": "No field visit possible"})
    assert closed["status"] == "unresolved" and len(closed["reviews"]) == 2


def test_more_evidence_starts_a_new_round(grower, staff):
    g, r = grower(), staff()
    case = g.case()
    g.ok("POST", f"/cases/{case['id']}/submit")
    r.ok("POST", f"/cases/{case['id']}/request-evidence", json={"note": "Please show the underside"})
    r.fails(409, "not_possible_now", "POST", f"/cases/{case['id']}/reviews", json=REVIEW)
    g.upload(case, leaf_photo(), "leaf_under")
    assert g.ok("POST", f"/cases/{case['id']}/submit")["round"] == 2
    assert r.ok("POST", f"/cases/{case['id']}/reviews", json=REVIEW)["status"] == "assessed"
    g.fails(409, "case_closed", "POST", f"/cases/{case['id']}/observations",
            json={"answers": [{"field": "spread", "value": "patches"}]})


def close_and_curate(g, r, curator, case):
    g.ok("POST", f"/cases/{case['id']}/submit")
    r.ok("POST", f"/cases/{case['id']}/reviews", json=REVIEW)
    curator.ok("PUT", f"/cases/{case['id']}/curation", json={
        "no_duplicate": True, "permissions_checked": True, "gaps_checked": True, "evidence_supports_label": True})


def open_zip(curator, export):
    z = zipfile.ZipFile(io.BytesIO(curator.ok("GET", f"/exports/{export['id']}/file").content))
    return z, [json.loads(line) for line in z.read("cases.jsonl").decode().splitlines()]


def test_export_and_withdrawing_training_permission(grower, staff, work):
    g, r, curator = grower(), staff(), staff("curator")
    g.ok("PUT", "/me/phone", json={"phone": "+919800000000"})
    yes, no = g.case(consents=["training", "follow_up"]), g.case()
    for c in (yes, no):
        g.say(c, **STORY, story_text="Ramesh from Umreth, leaves curling")
        g.upload(c, leaf_photo(3))
        work()
        close_and_curate(g, r, curator, c)
    first = curator.ok("POST", "/exports", json={"purpose": "training"})
    assert first["cases"] == [yes["code"]] and first["left_out"] == {"no_permission": 1}
    z, rows = open_zip(curator, first)
    row = rows[0]
    assert set(row) >= {"inputs", "labels", "outcomes"} and row["labels"][0]["provisional"]
    assert "upward_curl" not in json.dumps(row["inputs"])
    everything = json.dumps(rows) + z.read("manifest.json").decode()
    for secret in ("Ramesh", "9800000000", "referral\"", g.info["recovery_code"]):
        assert secret not in everything
    assert len([n for n in z.namelist() if n.startswith("photos/")]) == 1

    g.ok("POST", f"/cases/{yes['id']}/withdraw", json={"permissions": ["training"]})
    fresh = curator.ok("POST", "/exports", json={"purpose": "training"})
    assert fresh["cases"] == []
    old = next(e for e in curator.ok("GET", "/exports") if e["number"] == first["number"])
    assert old["withdrawn_since"] == [yes["code"]]
    curator.fails(409, "export_has_withdrawn_cases", "GET", f"/exports/{first['id']}/file")
    assert r.ok("GET", f"/cases/{yes['id']}")["code"] == yes["code"]  # case handling still allowed


def test_full_withdrawal_and_deletion(grower, staff, work):
    g, r, curator = grower(), staff(), staff("curator")
    case = g.case(consents=["training"])
    g.say(case, **STORY)
    m = g.upload(case, leaf_photo())
    g.ok("POST", f"/cases/{case['id']}/submit")
    work()
    g.ok("POST", f"/cases/{case['id']}/withdraw", json={"permissions": ["case_handling"]})
    r.fails(404, "case_not_found", "GET", f"/cases/{case['id']}")
    assert r.ok("GET", "/cases") == []
    assert not any(g.ok("GET", f"/cases/{case['id']}")["permissions"].values())
    g.fails(409, "case_withdrawn", "POST", f"/cases/{case['id']}/submit")
    todo = curator.ok("GET", "/deletions")[0]
    with SessionLocal() as db:
        key = db.get(Media, uuid.UUID(m["id"])).storage_key
    assert store.get(key)
    curator.ok("POST", f"/deletions/{todo['id']}/carry-out")
    with pytest.raises(FileNotFoundError):
        store.get(key)
    left = curator.ok("GET", f"/cases/{case['id']}")
    assert left["answers"] == {} and left["media"] == [] and left["suggestions"] == []


def test_practice_and_real_cases_never_mix(grower, staff):
    g, real, demo, curator = grower(), staff(), staff(practice=True), staff("curator")
    case = g.case(kind="demonstration", consents=["training"])
    assert case["code"].startswith("DEMO-")
    g.ok("POST", f"/cases/{case['id']}/submit")
    assert real.ok("GET", "/cases") == []
    real_id = next(x["id"] for x in curator.ok("GET", "/reviewers") if not x["is_practice"])
    curator.fails(409, "practice_and_real_do_not_mix", "POST", f"/cases/{case['id']}/assign",
                  json={"reviewer_id": real_id})
    done = demo.ok("POST", f"/cases/{case['id']}/reviews", json=REVIEW)
    assert done["reviews"][0]["is_practice"]
    curator.ok("PUT", f"/cases/{case['id']}/curation", json={
        "no_duplicate": True, "permissions_checked": True, "gaps_checked": True, "evidence_supports_label": True})
    assert curator.ok("POST", "/exports", json={"purpose": "training"})["cases"] == []
    practice = curator.ok("POST", "/exports", json={"purpose": "training", "practice": True})
    assert practice["cases"] == [case["code"]]
    z, _ = open_zip(curator, practice)
    assert "PRACTICE" in json.loads(z.read("manifest.json"))["warning"]
    assert curator.ok("GET", "/metrics")["started"] == 0


def test_a_real_report_needs_permission(grower):
    g = grower()
    plot = g.plot()
    g.fails(409, "permission_needed", "POST", "/cases", json={
        "client_id": str(uuid.uuid4()), "plot_id": plot["id"], "language": "gu", "consents": {"training": True}})


def test_guidance_waits_for_the_growers_own_plan_and_asks_at_most_two(grower):
    g = grower()
    case = g.case()
    g.fails(409, "plan_needed_first", "GET", f"/cases/{case['id']}/summary")
    g.fails(409, "plan_needed_first", "POST", f"/cases/{case['id']}/clarify")
    g.say(case, **STORY | {"prior_actions": ["sprayed"], "plan_next": "spray"})
    asked = []
    while q := g.ok("POST", f"/cases/{case['id']}/clarify")["question"]:
        assert g.ok("POST", f"/cases/{case['id']}/clarify")["question"] == q  # asking twice is one question
        asked.append(q)
        g.say(case, **{q: "unknown"})
    assert asked == ["spray_count", "underside_signs"]
    s = g.ok("GET", f"/cases/{case['id']}/summary")
    assert s["cause"] == "unresolved" and s["reasons"] == ["repeat_spray_planned"]


def test_follow_up(grower, staff):
    g = grower()
    case = g.case(consents=["follow_up"])
    sent = g.ok("POST", f"/cases/{case['id']}/submit")
    f = sent["follow_ups"][0]
    url = f"/cases/{case['id']}/follow-ups/{f['id']}"
    body = {"change": "same", "purchased": "yes", "cost_inr": 0}
    g.fails(409, "follow_up_too_early", "POST", url, json=body)
    with SessionLocal() as db:
        db.execute(update(FollowUp).values(due_from=now().date() - timedelta(days=1)))
        db.commit()
    g.fails(422, "zero_cost_needs_confirming", "POST", url, json=body)
    g.upload(case, leaf_photo(9), follow_up_id=f["id"])
    done = g.ok("POST", url, json={"change": "same", "purchased": "yes"})
    assert done["follow_ups"][0]["answers"]["cost_inr"] is None  # unknown stays unknown
    assert missing(done)["photo_leaf_top"] == "not_taken"  # a later photo does not fill the first gap


def test_photo_details_are_removed_and_doubtful_photos_held(grower, staff, work):
    g, r, curator = grower(), staff(), staff("curator")
    exif = Image.Exif()
    exif[0x8825] = {1: "N", 2: (22.0, 41.0, 0.0), 3: "E", 4: (73.0, 7.0, 0.0)}
    case = g.case()
    good = g.upload(case, leaf_photo(exif=exif))
    grey = g.upload(case, leaf_photo(5, colour=(120, 120, 120)), "whole_plant")
    blurry = g.upload(case, leaf_photo(blur=True), "leaf_under")
    g.ok("POST", f"/cases/{case['id']}/submit")
    assert r.ok("GET", f"/cases/{case['id']}")["photos_waiting"] == 3
    work()
    stored = Image.open(io.BytesIO(g.ok("GET", f"/media/{good['id']}/content").content))
    assert not stored.getexif() and not {"exif", "xmp", "comment"} & set(stored.info)
    seen = r.ok("GET", f"/cases/{case['id']}")
    assert {m["id"] for m in seen["media"]} == {good["id"], blurry["id"]}
    assert missing(seen)["photo_leaf_under"] == "poor_quality"
    r.fails(404, "file_not_found", "GET", f"/media/{grey['id']}/content")
    curator.ok("POST", f"/media/{grey['id']}/sharing", json={"decision": "cleared"})
    assert len(r.ok("GET", f"/cases/{case['id']}")["media"]) == 3


def test_bad_uploads_are_refused(grower):
    g = grower()
    case = g.case()
    data = b"%PDF-1.4 " + b"x" * 5000
    m = g.announce(case, data)
    g.fails(422, "photo_not_readable", "PUT", f"/media/{m['id']}/chunks/0", content=data)
    photo = leaf_photo()
    m = g.announce(case, photo)
    g.fails(422, "chunk_does_not_fit", "PUT", f"/media/{m['id']}/chunks/7", content=photo[:100])
    g.fails(413, "chunk_too_large", "PUT", f"/media/{m['id']}/chunks/0", content=photo + photo)
    assert g.ok("GET", f"/cases/{case['id']}")["media"][0]["status"] == "uploading"


def test_boundary_needs_its_own_permission_and_goes_when_withdrawn(grower):
    g = grower()
    plot = g.plot()
    url = f"/plots/{plot['id']}/boundary"
    assert g.http.put("/api" + url, json={"points": SQUARE}).status_code == 422
    assert g.ok("PUT", url, json={"points": SQUARE, "permission": True})["boundary"]["type"] == "Polygon"
    g.fails(422, "boundary_outside_gujarat", "PUT", url, json={"points": [[0, 0], [1, 0], [1, 1]],
                                                               "permission": True})
    case = g.case(plot, consents=["field_data"])
    g.ok("POST", f"/cases/{case['id']}/withdraw", json={"permissions": ["field_data"]})
    with SessionLocal() as db:
        assert db.scalar(select(FieldBoundary)) is None
        assert db.scalar(select(Case)).withdrawn_at is None


def test_recovery_code_and_sign_in_limits(grower):
    g = grower()
    case = g.case()
    from conftest import Person
    r = g.http.post("/api/recover", json={"code": g.info["recovery_code"].lower().replace("-", " ")})
    assert Person(r.json()["token"]).ok("GET", f"/cases/{case['id']}")["code"] == case["code"]
    codes = [g.http.post("/api/recover", json={"code": "WRONG"}).status_code for _ in range(10)]
    assert codes[0] == 401 and codes[-1] == 429


def test_metrics_count_what_the_app_missed(grower, staff):
    g, r, curator = grower(), staff(), staff("curator")
    for answers in (STORY, STORY | {"spread": "most_field"}):
        case = g.case()
        g.say(case, **answers)
        g.upload(case, leaf_photo())
        g.ok("POST", f"/cases/{case['id']}/submit")
        r.ok("POST", f"/cases/{case['id']}/reviews", json=REVIEW)
    g.case()
    n = curator.ok("GET", "/metrics")
    assert (n["started"], n["completed"], n["reviewed"], n["farms"]) == (3, 2, 2, 1)
    assert (n["referral"]["needed"], n["referral"]["needed_and_referred"], n["referral"]["needed_but_missed"]) == (
        2, 1, 1)
