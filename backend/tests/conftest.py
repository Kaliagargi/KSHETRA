"""A real PostgreSQL with PostGIS for every test run; no fake database.

Uses TEST_DATABASE_URL when given (an empty database, owner login). Otherwise it starts a
private server from the PostgreSQL programs installed on this machine.
"""

from __future__ import annotations

import base64
import os
import shutil
import subprocess
import tempfile
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from kshetra.adapters.cipher import EnvelopeCipher, LocalMasterKey
from kshetra.adapters.clock import INDIA
from kshetra.adapters.db.work import SqlDatabase
from kshetra.adapters.local.files_queue import FolderFiles
from kshetra.adapters.local.login import LocalLogin
from kshetra.api.app import create_app
from kshetra.config import Settings
from kshetra.domain.types import Role, User
from kshetra.ports import Deps
from kshetra.services.accounts import add_user
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.pool import NullPool

BACKEND = Path(__file__).parent.parent
MODEL = BACKEND.parent / "models" / "v0.1"
KEY = base64.b64encode(b"k" * 32).decode()
CENTRE = "Test Centre"
SQUARE = {  # about 200 m by 200 m near Kanpur
    "type": "Polygon",
    "coordinates": [
        [[80.2, 26.4], [80.202, 26.4], [80.202, 26.4018], [80.2, 26.4018], [80.2, 26.4]]
    ],
}


def _programs() -> Path:
    found = shutil.which("initdb")
    folders = sorted(Path("/usr/lib/postgresql").glob("*/bin"), reverse=True)
    if found:
        return Path(found).parent
    if folders:
        return folders[0]
    pytest.exit("install PostgreSQL with PostGIS, or set TEST_DATABASE_URL")


@pytest.fixture(scope="session")
def owner_url() -> Iterator[str]:
    if url := os.environ.get("TEST_DATABASE_URL"):
        yield url
        return
    programs, folder = _programs(), Path(tempfile.mkdtemp(prefix="kshetra-pg-"))
    prefix: list[str] = []
    if os.getuid() == 0:  # PostgreSQL refuses to run as root
        shutil.chown(folder, "postgres", "postgres")
        prefix = ["setpriv", "--reuid=postgres", "--regid=postgres", "--clear-groups"]

    def run(*args: str) -> None:
        done = subprocess.run([*prefix, *args], capture_output=True, text=True, cwd="/")
        assert done.returncode == 0, done.stderr

    data = str(folder / "data")
    run(
        str(programs / "initdb"),
        "-D",
        data,
        "-U",
        "owner",
        "-A",
        "trust",
        "-E",
        "UTF8",
        "--no-sync",
    )
    options = f"-k {folder} -c listen_addresses='' -c fsync=off"
    log = str(folder / "log")
    run(str(programs / "pg_ctl"), "-D", data, "-l", log, "-o", options, "-w", "start")
    yield f"postgresql+psycopg://owner@/postgres?host={folder}"
    run(str(programs / "pg_ctl"), "-D", data, "-m", "immediate", "stop")
    shutil.rmtree(folder)


@pytest.fixture(scope="session")
def owner(owner_url: str) -> Engine:
    engine = create_engine(owner_url, poolclass=NullPool)
    config = Config(str(BACKEND / "alembic.ini"))
    with engine.connect() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "head")
        connection.commit()
    return engine


def _as_role(url: str, role: str) -> Engine:
    """The application connects as a role that owns nothing, exactly as online."""
    engine = create_engine(url, poolclass=NullPool)
    from sqlalchemy import event

    @event.listens_for(engine, "connect")
    def set_role(connection: Any, _record: Any) -> None:
        connection.execute(f"SET SESSION AUTHORIZATION {role}")
        connection.commit()

    return engine


CHANGING = (
    "users, sessions, login_states, memberships, organisations, fields, jobs, weather_days,"
    " source_status, idempotency_keys, usage_counts, audit_log, predictions"
)


@pytest.fixture
def clean(owner: Engine) -> None:
    with owner.begin() as connection:
        connection.execute(text(f"TRUNCATE {CHANGING} CASCADE"))
        connection.execute(
            text("DELETE FROM crops WHERE created_at > (SELECT min(created_at) FROM crops)")
        )
        connection.execute(text("DELETE FROM crop_periods"))
        connection.execute(text("DELETE FROM crop_values"))
        connection.exec_driver_sql(
            "INSERT INTO crop_values (crop_id, version, key, number, source_url) "
            "SELECT id, 1, 'kc_start', 0.4, 'https://www.fao.org/x' FROM crops"
        )


@pytest.fixture
def api_db(clean: None, owner_url: str) -> SqlDatabase:
    return SqlDatabase(_as_role(owner_url, "kshetra_api"), CENTRE)


@pytest.fixture
def worker_db(clean: None, owner_url: str) -> SqlDatabase:
    return SqlDatabase(_as_role(owner_url, "kshetra_worker"), CENTRE)


class FixedClock:
    """Real time by default; a test may set another day."""

    def __init__(self) -> None:
        self.at: datetime | None = None

    def now(self) -> datetime:
        return self.at or datetime.now(UTC)

    def today_india(self) -> date:
        return self.now().astimezone(INDIA).date()


@dataclass
class ListQueue:
    sent: list[UUID] = field(default_factory=list)

    def send(self, job_id: UUID) -> None:
        self.sent.append(job_id)


@pytest.fixture
def queue() -> ListQueue:
    return ListQueue()


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock()


@pytest.fixture
def deps(api_db: SqlDatabase, queue: ListQueue, clock: FixedClock, tmp_path: Path) -> Deps:
    return Deps(
        db=api_db,
        queue=queue,
        files=FolderFiles(tmp_path / "files"),
        cipher=EnvelopeCipher(LocalMasterKey(KEY)),
        login=LocalLogin(tmp_path, "http://testserver"),
        clock=clock,
        max_predictions_per_day=3,
    )


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        app_env="local",
        app_base_url="http://testserver",
        database_host="unused",
        database_user="unused",
        csrf_secret="c" * 40,
        local_folder=tmp_path,
    )


class Person:
    """A logged-in browser."""

    def __init__(self, client: TestClient, user: User) -> None:
        self.client = client
        self.user = user
        self.csrf = client.get("/api/v1/me").json()["csrf_token"]

    def call(self, method: str, path: str, body: Any = None, key: str | None = None) -> Any:
        headers = {"X-CSRF-Token": self.csrf, "Idempotency-Key": key or uuid4().hex}
        return self.client.request(method, f"/api/v1{path}", json=body, headers=headers)

    def new_field(self, **changes: Any) -> str:
        body = {"name": "North field", "boundary": SQUARE, "crop": "chana"} | changes
        reply = self.call("POST", "/fields", body)
        assert reply.status_code == 201, reply.text
        return str(reply.json()["id"])


class World:
    def __init__(self, settings: Settings, deps: Deps) -> None:
        self.settings = settings
        self.deps = deps
        self.app = create_app(settings, deps)
        self._count = 0

    def visitor(self) -> TestClient:
        return TestClient(self.app, follow_redirects=False)

    def person(self, role: Role = Role.FARMER) -> Person:
        self._count += 1
        name = f"{role.value}_{self._count}"
        user, password = add_user(self.deps, None, name, name.title(), role, "en", "+919999900000")
        client = self.visitor()
        self.log_in(client, name, password)
        return Person(client, user)

    def log_in(self, client: TestClient, username: str, password: str) -> None:
        start = client.get("/api/v1/auth/login")
        state = parse_qs(urlsplit(start.headers["location"]).query)["state"][0]
        form = {"state": state, "username": username, "password": password}
        checked = client.post("/api/v1/auth/local", data=form)
        assert checked.status_code == 303, checked.text
        done = client.get(checked.headers["location"])
        assert done.headers["location"].endswith("/fields"), done.headers


@pytest.fixture
def world(settings: Settings, deps: Deps) -> World:
    return World(settings, deps)
