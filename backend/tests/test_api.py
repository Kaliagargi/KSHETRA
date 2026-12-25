"""The API as a browser uses it, against a real database with row-level security on."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from typing import Any
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import pytest
from conftest import BACKEND, SQUARE, FixedClock, ListQueue, World
from fastapi.routing import APIRoute
from kshetra.domain.states import STATES
from kshetra.domain.types import Role
from kshetra.manage import openapi_text
from soil_model.crops import POSSIBLE
from sqlalchemy import Engine, text

TODAY = date.today()
FULL = {
    "kc_start": 0.4, "kc_middle": 1.0, "kc_end": 0.35, "stage_start_days": 20,
    "stage_development_days": 30, "stage_middle_days": 40, "stage_late_days": 20,
    "root_depth_m": 0.6, "dryness_fraction": 0.5,
}  # fmt: skip


def code(reply: Any) -> str:
    return str(reply.json()["code"])


# Login and sessions --------------------------------------------------------------------------


def test_every_route_names_its_roles_or_is_listed_as_open(world: World) -> None:
    open_routes = {"/health", "/api/v1/auth/login", "/api/v1/auth/callback", "/api/v1/auth/local"}
    seen = 0

    def walk(routes: Any) -> Any:
        for route in routes:
            if isinstance(route, APIRoute):
                yield route
            elif inner := getattr(route, "routes", None) or getattr(
                getattr(route, "original_router", None), "routes", None
            ):
                yield from walk(inner)

    prefixed = set()
    for route in walk(world.app.routes):
        seen += 1
        roles = [getattr(d.call, "allowed_roles", None) for d in route.dependant.dependencies]
        if not any(roles):
            prefixed.add(route.path.removeprefix("/api/v1"))
    assert seen > 30
    assert prefixed <= {r.removeprefix("/api/v1") for r in open_routes}


def test_without_login_nothing_opens(world: World) -> None:
    reply = world.visitor().get("/api/v1/fields")
    assert reply.status_code == 401
    assert code(reply) == "not_logged_in"
    assert reply.headers["cache-control"] == "no-store"


def test_a_wrong_password_and_a_used_state_are_refused(world: World) -> None:
    client = world.visitor()
    start = client.get("/api/v1/auth/login")
    state = parse_qs(urlsplit(start.headers["location"]).query)["state"][0]
    form = {"state": state, "username": "nobody", "password": "x"}
    assert client.post("/api/v1/auth/local", data=form).status_code == 401
    other = world.visitor()  # no state cookie: a link sent by someone else must not work
    done = other.get(f"/api/v1/auth/callback?state={state}&code=abc")
    assert done.headers["location"].endswith("/login?failed=1")


def test_login_never_sends_people_to_another_site(world: World, owner: Engine) -> None:
    for bad in ("https://evil.example", "//evil.example", "/\\evil.example"):
        world.visitor().get("/api/v1/auth/login", params={"next": bad})
    with owner.connect() as connection:
        paths = connection.execute(text("SELECT DISTINCT return_path FROM login_states")).scalars()
        assert set(paths) == {"/fields"}


def test_changes_need_the_page_token(world: World) -> None:
    farmer = world.person()
    farmer.csrf = "wrong"
    reply = farmer.call("PATCH", "/me/settings", {"confirm_estimates": False})
    assert (reply.status_code, code(reply)) == (403, "csrf_failed")


def test_logout_and_old_sessions_end(world: World, owner: Engine) -> None:
    first, second = world.person(), world.person()
    assert first.call("POST", "/auth/logout").status_code == 200
    assert first.client.get("/api/v1/me").status_code == 401
    with owner.begin() as connection:
        connection.execute(text("UPDATE sessions SET last_used_at = now() - interval '13 hours'"))
    assert second.client.get("/api/v1/me").status_code == 401


def test_settings_are_saved(world: World) -> None:
    farmer = world.person()
    assert farmer.client.get("/api/v1/me").json()["confirm_estimates"] is True
    farmer.call("PATCH", "/me/settings", {"confirm_estimates": False})
    farmer.call("PATCH", "/me/settings", {"language": "hi"})
    me = farmer.client.get("/api/v1/me").json()
    assert (me["confirm_estimates"], me["language"]) == (False, "hi")


# Fields --------------------------------------------------------------------------------------


def test_create_read_change_delete_a_field(world: World) -> None:
    farmer = world.person()
    irrigated = {"day": str(TODAY - timedelta(days=3)), "amount_mm": None}
    field_id = farmer.new_field(state="Uttar Pradesh", last_irrigation=irrigated)
    field = farmer.call("GET", f"/fields/{field_id}").json()
    assert field["season"]["crop_name"] == "chickpea"  # "chana" is another name for it
    assert field["season"]["sowing_source"] == "unknown"
    assert 3.5 < field["area_ha"] < 4.5
    assert len(farmer.call("GET", f"/fields/{field_id}/irrigations").json()) == 1

    path = f"/fields/{field_id}"
    assert farmer.call("PATCH", path, {"version": 1, "name": "Well side"}).status_code == 204
    smaller = {
        "type": "Polygon",
        "coordinates": [[[80.2, 26.4], [80.201, 26.4], [80.201, 26.401], [80.2, 26.4]]],
    }
    assert farmer.call("PATCH", path, {"version": 1, "boundary": smaller}).status_code == 204
    late = farmer.call("PATCH", path, {"version": 1, "name": "Too late"})
    assert (late.status_code, code(late)) == (409, "out_of_date")
    assert farmer.call("GET", path).json()["version"] == 2

    assert farmer.call("DELETE", path).status_code == 204
    assert farmer.call("GET", path).status_code == 404


@pytest.mark.parametrize(
    ("ring", "expected"),
    [
        ([[77, 28], [77.001, 28.001], [77.001, 28], [77, 28.001], [77, 28]], "boundary_invalid"),
        ([[77, 28], [77.001, 28], [77.001, 28.001]], "boundary_invalid"),
        ([[2, 48], [2.001, 48], [2.001, 48.001], [2, 48]], "boundary_outside_india"),
        ([[77, 28], [78, 28], [78, 29], [77, 28]], "area_out_of_range"),
        ([[77, 28], [77.0001, 28], [77.0001, 28.0001], [77, 28]], "area_out_of_range"),
    ],
)
def test_bad_boundaries(world: World, ring: Any, expected: str) -> None:
    boundary = {"type": "Polygon", "coordinates": [ring]}
    body = {"name": "x", "boundary": boundary, "crop": "chana"}
    reply = world.person().call("POST", "/fields", body)
    assert (reply.status_code, code(reply)) == (422, expected)


def test_the_same_key_makes_one_field(world: World) -> None:
    farmer = world.person()
    body = {"name": "One", "boundary": SQUARE, "crop": "chana"}
    first = farmer.call("POST", "/fields", body, key="same-key-1")
    again = farmer.call("POST", "/fields", body, key="same-key-1")
    assert first.json() == again.json()
    assert len(farmer.call("GET", "/fields").json()) == 1
    other = farmer.call("POST", "/fields", body | {"name": "Two"}, key="same-key-1")
    assert code(other) == "key_reused"


def test_other_people_cannot_see_or_touch_a_field(world: World) -> None:
    field_id = world.person().new_field()
    for role in Role:
        stranger = world.person(role)
        assert stranger.call("GET", "/fields").json() == []
        for method, path, body in (
            ("GET", "", None),
            ("PATCH", "", {"version": 1, "name": "Mine"}),
            ("DELETE", "", None),
            ("GET", "/irrigations", None),
            ("POST", "/irrigations", {"day": str(TODAY)}),
            ("POST", "/predictions", None),
            ("GET", "/predictions/latest", None),
            ("PUT", "/share", {"wording": "share-v1-en"}),
            ("DELETE", "/share", None),
            ("POST", "/sowing-date", {"earliest": str(TODAY), "latest": str(TODAY)}),
        ):
            reply = stranger.call(method, f"/fields/{field_id}{path}", body)
            assert (reply.status_code, code(reply)) == (404, "not_found"), (role, method, path)


def test_the_centre_reads_only_while_a_field_is_shared(world: World, owner: Engine) -> None:
    farmer, centre = world.person(), world.person(Role.CENTRE)
    field_id = farmer.new_field()
    path = f"/fields/{field_id}"
    assert farmer.call("PUT", f"{path}/share", {"wording": "share-v1-en"}).status_code == 204
    assert [f["id"] for f in centre.call("GET", "/fields").json()] == [field_id]
    assert centre.call("GET", path).json()["shared"] is True
    assert centre.call("PATCH", path, {"version": 1, "name": "Ours"}).status_code == 404
    assert centre.call("DELETE", path).status_code == 404
    assert farmer.call("DELETE", f"{path}/share").status_code == 204
    assert centre.call("GET", path).status_code == 404
    with owner.connect() as connection:
        row = connection.execute(text("SELECT wording, ended_at FROM consents")).one()
        assert row.wording == "share-v1-en"
        assert row.ended_at is not None


def test_dates(world: World) -> None:
    farmer = world.person()
    path = f"/fields/{farmer.new_field()}"
    tomorrow, old = str(TODAY + timedelta(days=2)), str(TODAY - timedelta(days=400))
    for day in (tomorrow, old):
        assert code(farmer.call("POST", f"{path}/irrigations", {"day": day})) == "date_invalid"
        bad = {"earliest": day, "latest": day}
        assert code(farmer.call("POST", f"{path}/sowing-date", bad)) == "date_invalid"
    too_much = farmer.call("POST", f"{path}/irrigations", {"day": str(TODAY), "amount_mm": 301})
    assert too_much.json()["fields"] == ["amount_mm"]


def test_the_question_about_an_estimated_date_follows_the_setting(
    world: World, owner: Engine
) -> None:
    farmer = world.person()
    path = f"/fields/{farmer.new_field()}"
    assert farmer.call("GET", path).json()["ask_sowing"] is False
    with owner.begin() as connection:
        connection.execute(
            text(
                "UPDATE crop_seasons SET sowing_earliest = current_date - 40,"
                " sowing_latest = current_date - 30, sowing_source = 'estimate'"
            )
        )
    assert farmer.call("GET", path).json()["ask_sowing"] is True
    farmer.call("PATCH", "/me/settings", {"confirm_estimates": False})
    assert farmer.call("GET", path).json()["ask_sowing"] is False
    farmer.call("PATCH", "/me/settings", {"confirm_estimates": True})
    day = str(TODAY - timedelta(days=35))
    farmer.call("POST", f"{path}/sowing-date", {"earliest": day, "latest": day})
    field = farmer.call("GET", path).json()
    assert field["ask_sowing"] is False
    assert field["season"]["sowing_source"] == "farmer"


# Predictions ---------------------------------------------------------------------------------


def test_one_prediction_at_a_time_and_a_daily_limit(
    world: World, queue: ListQueue, owner: Engine
) -> None:
    farmer = world.person()
    path = f"/fields/{farmer.new_field()}/predictions"
    first = farmer.call("POST", path)
    assert first.status_code == 202
    assert [str(j) for j in queue.sent] == [first.json()["id"]]
    assert farmer.call("GET", f"/jobs/{first.json()['id']}").json()["status"] == "queued"
    for _ in range(5):  # refused requests do not use up the limit
        assert code(farmer.call("POST", path)) == "already_running"
    for expected in (202, 202, 429):
        with owner.begin() as connection:
            connection.execute(text("UPDATE jobs SET status = 'done'"))
        assert farmer.call("POST", path).status_code == expected
    assert world.person().call("GET", f"/jobs/{first.json()['id']}").status_code == 404


# Crops ---------------------------------------------------------------------------------------


def test_crop_names(world: World, queue: ListQueue) -> None:
    farmer = world.person()
    find = lambda name: farmer.client.get("/api/v1/crops", params={"name": name}).json()  # noqa: E731
    assert find("  CHANA ")["sure"]["name"] == "chickpea"
    assert find("चना")["sure"]["name"] == "chickpea"
    assert find("chikpea")["sure"] is None
    assert find("chikpea")["did_you_mean"][0]["name"] == "chickpea"
    assert find("dragonfruit") == {"sure": None, "did_you_mean": []}
    bad = farmer.client.get("/api/v1/crops", params={"name": "a <script>"})
    assert code(bad) == "crop_name_invalid"
    farmer.new_field(crop="Dragonfruit")
    assert len(queue.sent) == 1  # a new crop starts one search
    assert find("dragonfruit")["sure"]["name"] == "dragonfruit"


def test_values_need_a_source_and_an_admin(world: World) -> None:
    centre, admin, farmer = (world.person(r) for r in (Role.CENTRE, Role.ADMIN, Role.FARMER))
    field = f"/fields/{farmer.new_field()}"
    crop = next(c for c in centre.call("GET", "/crops/all").json() if c["name"] == "chickpea")
    path = f"/crops/{crop['id']}"
    detail = centre.call("GET", f"{path}/sources").json()
    assert set(detail["needed"]) == set(POSSIBLE)

    def values(url: str, **changes: float) -> dict[str, Any]:
        pairs = (FULL | changes).items()
        return {"values": [{"key": k, "number": v, "source_url": url} for k, v in pairs]}

    good = "https://www.fao.org/page"
    for bad in (values(""), values("javascript:alert(1)"), values(good, kc_middle=11)):
        assert code(centre.call("PUT", f"{path}/values", bad)) == "crop_values_invalid"
    assert farmer.call("PUT", f"{path}/values", values(good)).status_code == 404
    part = {"values": values(good)["values"][:3]}
    version = centre.call("PUT", f"{path}/values", part).json()["version"]
    incomplete = admin.call("POST", f"/admin{path}/approve", {"version": version})
    assert code(incomplete) == "crop_values_invalid"

    version = centre.call("PUT", f"{path}/values", values(good)).json()["version"]
    assert farmer.call("GET", field).json()["season"]["crop_ready"] is False
    approve = {"version": version}
    assert centre.call("POST", f"/admin{path}/approve", approve).status_code == 404
    old = admin.call("POST", f"/admin{path}/approve", {"version": version - 1})
    assert old.status_code == 404  # only what is on the screen now
    assert admin.call("POST", f"/admin{path}/approve", approve).status_code == 204
    assert farmer.call("GET", field).json()["season"]["crop_ready"] is True


def test_sowing_periods(world: World, clock: FixedClock) -> None:
    clock.at = datetime(2026, 12, 20, 6, tzinfo=UTC)
    centre, admin, farmer = (world.person(r) for r in (Role.CENTRE, Role.ADMIN, Role.FARMER))
    field = f"/fields/{farmer.new_field(state='Bihar')}"
    crop = centre.client.get("/api/v1/crops", params={"name": "chana"}).json()["sure"]["id"]
    period = {"state": "Bihar", "first": [10, 15], "last": [11, 15], "source_url": "https://x.in/a"}
    assert centre.call("PUT", f"/crops/{crop}/sowing-period", period).status_code == 204
    assert farmer.call("GET", field).json()["usual_period"] is None  # not approved yet
    admin.call("POST", f"/admin/crops/{crop}/approve-period", {"state": "Bihar"})
    expected = {"earliest": "2026-10-15", "latest": "2026-11-15"}
    assert farmer.call("GET", field).json()["usual_period"] == expected


# Samples, admin and personal data ------------------------------------------------------------


def test_samples_only_inside_shared_fields(world: World) -> None:
    farmer, centre = world.person(), world.person(Role.CENTRE)
    field_id = farmer.new_field()
    sample = {
        "field_id": field_id, "lon": 80.201, "lat": 26.401, "top_cm": 0, "bottom_cm": 10,
        "taken_at": datetime.now(UTC).isoformat(), "moisture_pct": 14.0, "by_weight": True,
        "method": "oven",
    }  # fmt: skip
    assert centre.call("POST", "/samples", sample).status_code == 404
    farmer.call("PUT", f"/fields/{field_id}/share", {"wording": "share-v1-hi"})
    assert farmer.call("POST", "/samples", sample).status_code == 404
    assert code(centre.call("POST", "/samples", sample | {"lon": 80.3})) == "sample_invalid"
    assert centre.call("POST", "/samples", sample).status_code == 201
    assert centre.call("GET", "/evaluations").json()["pairs"] == []  # nothing was predicted before


def test_admin_manages_accounts(world: World) -> None:
    admin = world.person(Role.ADMIN)
    new = {"username": "ramesh", "display_name": "Ramesh", "role": "farmer", "phone": "9876543210"}
    first = admin.call("POST", "/admin/users", new).json()["first_password"]
    assert code(admin.call("POST", "/admin/users", new)) == "name_taken"
    client = world.visitor()
    world.log_in(client, "ramesh", first)
    users = {u["username"]: u["id"] for u in admin.call("GET", "/admin/users").json()}
    assert admin.call("POST", f"/admin/users/{users['ramesh']}/disable").status_code == 204
    assert client.get("/api/v1/me").status_code == 401
    own = admin.call("POST", f"/admin/users/{admin.user.id}/disable")
    assert code(own) == "last_admin"
    assert admin.call("POST", f"/admin/users/{uuid4()}/reset").status_code == 404
    assert world.person().call("GET", "/admin/users").status_code == 404
    assert admin.call("GET", "/admin/system").status_code == 200


def test_people_can_take_and_delete_their_data(world: World, owner: Engine) -> None:
    farmer = world.person()
    farmer.new_field()
    data = farmer.call("GET", "/me/export").json()
    assert data["phone"] == "+919999900000"
    assert data["fields"][0]["crop"] == "chickpea"
    with owner.connect() as connection:
        stored = connection.execute(text("SELECT phone_encrypted FROM users")).scalars().one()
        assert b"99999" not in bytes(stored)
    assert farmer.call("DELETE", "/me", {"username": "someone"}).status_code == 404
    assert farmer.call("DELETE", "/me", {"username": farmer.user.username}).status_code == 204
    assert farmer.client.get("/api/v1/me").status_code == 401
    with owner.connect() as connection:
        for table in ("users", "fields", "sessions", "crop_seasons"):
            assert connection.execute(text(f"SELECT count(*) FROM {table}")).scalar() == 0


def test_large_bodies_and_wrong_shapes_are_refused(world: World) -> None:
    farmer = world.person()
    assert farmer.call("POST", "/fields", {"name": "x" * 200_000}).status_code == 413
    reply = farmer.call("POST", "/fields", {"name": "x", "secret": "hello"})
    assert code(reply) == "input_invalid"
    assert "hello" not in reply.text


def test_the_website_uses_the_present_api_and_states() -> None:
    root = BACKEND.parent
    description = (root / "docs" / "openapi.json").read_text()
    assert description == openapi_text(), "run: python -m kshetra.manage write-openapi"
    assert json.loads((root / "web" / "lib" / "states.json").read_text()) == list(STATES)
