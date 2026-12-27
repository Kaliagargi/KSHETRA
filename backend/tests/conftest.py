import hashlib
import io
import os
import tempfile
import uuid

import pytest

os.environ["DATABASE_URL"] = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+psycopg://kshetra:kshetra@localhost:5432/kshetra_test")
os.environ["MEDIA_DIR"] = tempfile.mkdtemp()
# Every outside service is off unless a test turns it on.
os.environ.update(WEATHER_ENABLED="false", SATELLITE_ENABLED="false", GEMINI_ENABLED="false", MODEL_DIR="",
                  STORAGE="local")

import numpy as np  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app import worker  # noqa: E402
from app.db import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import User  # noqa: E402
from app.security import hash_password, random_code  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def database():
    if "test" not in engine.url.database:
        pytest.exit("Refusing to run: the tests empty the database, and its name does not contain 'test'.")
    with engine.begin() as c:
        c.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
    command.upgrade(Config(os.path.join(os.path.dirname(__file__), "..", "alembic.ini")), "head")


@pytest.fixture(autouse=True)
def empty():
    yield
    with engine.begin() as c:
        c.execute(text("TRUNCATE " + ", ".join(t.name for t in Base.metadata.sorted_tables) + " CASCADE"))


def leaf_photo(seed=0, blur=False, exif=None, colour=(60, 140, 50), fmt="JPEG") -> bytes:
    """A drawn stand-in for a leaf photo. Good enough for file handling, meaningless for plant health."""
    rng = np.random.default_rng(seed)
    noise = rng.integers(-40, 40, (1000, 1400, 1))
    img = Image.fromarray(np.clip(np.array(colour) + noise * (not blur), 0, 255).astype("uint8"))
    out = io.BytesIO()
    img.save(out, fmt, **({"exif": exif} if exif else {}))
    return out.getvalue()


class Person:
    def __init__(self, token, info=None):
        self.http = TestClient(app, headers={"Authorization": f"Bearer {token}"})
        self.info = info or {}

    def ok(self, method, path, **kw):
        r = self.http.request(method, "/api" + path, **kw)
        assert r.status_code < 300, (r.status_code, r.text)
        return r.json() if r.content and "json" in r.headers["content-type"] else r

    def fails(self, status, code, method, path, **kw):
        r = self.http.request(method, "/api" + path, **kw)
        assert (r.status_code, r.json()["detail"]["code"]) == (status, code), r.text
        return r.json()["detail"]

    def plot(self, **kw):
        return self.ok("POST", "/plots", json={"client_id": str(uuid.uuid4()), "district": "Anand",
                                               "planted_on": None} | kw)

    def case(self, plot=None, consents=(), kind="prospective", **kw):
        plot = plot or self.plot()
        return self.ok("POST", "/cases", json={
            "client_id": str(uuid.uuid4()), "plot_id": plot["id"], "language": "gu", "kind": kind,
            "consents": {"case_handling": True, **dict.fromkeys(consents, True)}} | kw)

    def say(self, case, source="selected", **answers):
        return self.ok("POST", f"/cases/{case['id']}/observations", json={
            "answers": [{"field": k, "value": v, "source": source} for k, v in answers.items()]})

    def announce(self, case, data, view="leaf_top", client_id=None, **kw):
        return self.ok("POST", f"/cases/{case['id']}/media", json={
            "client_id": client_id or str(uuid.uuid4()), "view": view, "size": len(data),
            "sha256": hashlib.sha256(data).hexdigest()} | kw)

    def upload(self, case, data, view="leaf_top", **kw):
        m = self.announce(case, data, view, **kw)
        for at in range(m["received"], m["size"], m["chunk_size"]):
            m = self.ok("PUT", f"/media/{m['id']}/chunks/{at}", content=data[at:at + m["chunk_size"]])
        return m


STORY = {"onset": "1_to_2_weeks", "affected_parts": ["new_leaves"], "spread": "few_plants",
         "prior_actions": ["nothing"], "plan_next": "wait", "purchase_intent": "no"}
REVIEW = {"findings": ["upward_curl"], "causes": ["thrips"], "basis": "photo_review", "certainty": "low",
          "inspection_needed": True, "referral_reason": "Need to look under the leaves",
          "next_step": "Ask for a field visit"}


@pytest.fixture
def grower():
    def make():
        r = TestClient(app).post("/api/growers", json={"language": "gu"}).json()
        return Person(r["token"], r)
    return make


@pytest.fixture
def staff():
    def make(role="reviewer", practice=False, speciality="entomology"):
        login = "s" + random_code(8).lower()
        with SessionLocal() as db:
            db.add(User(role=role, code="S-" + random_code(6), login=login, speciality=speciality,
                        password_hash=hash_password("correct horse"), is_practice=practice))
            db.commit()
        r = TestClient(app).post("/api/login", json={"login": login, "password": "correct horse"})
        assert r.status_code == 200, r.text
        return Person(r.json()["token"], r.json())
    return make


@pytest.fixture
def work():
    def run():
        n = 0
        while True:
            with SessionLocal() as db:
                if not worker.run_one(db):
                    return n
            n += 1
    return run
