"""Outside services with prepared answers, AWS with moto, and small rules."""

from __future__ import annotations

import io
import json
from datetime import UTC, date, datetime
from typing import Any
from uuid import uuid4

import boto3
import httpx
import jwt
import numpy as np
import pytest
import tifffile
from conftest import KEY, SQUARE, World
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from kshetra.adapters.aws.cognito import CognitoLogin
from kshetra.adapters.aws.files_queue import S3Files, SqsQueue
from kshetra.adapters.cipher import EnvelopeCipher, KmsMasterKey, LocalMasterKey
from kshetra.adapters.satellite.copernicus import Copernicus
from kshetra.adapters.search.langsearch import LangSearch, is_trusted
from kshetra.adapters.weather.open_meteo import OpenMeteo
from kshetra.api.app import create_app
from kshetra.config import Settings, read_parameters
from kshetra.domain.crop_lookup import build_queries, clean_crop_name
from kshetra.domain.errors import CropNameInvalid, NotLoggedIn
from kshetra.domain.seasons import latest_period
from kshetra.domain.types import SowingPeriod
from kshetra.logs import clean_log
from kshetra.services.samples import rank_agreement
from moto import mock_aws
from pydantic import ValidationError
from shapely.geometry import shape
from soil_model.patches import make_cells

REGION = "ap-south-1"


@pytest.fixture
def aws(monkeypatch: pytest.MonkeyPatch) -> Any:
    for name in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"):
        monkeypatch.setenv(name, "testing")
    monkeypatch.setenv("AWS_DEFAULT_REGION", REGION)
    with mock_aws():
        yield


def client(answer: Any) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(answer))


def test_weather_is_read_with_wind_at_two_metres() -> None:
    seen: list[httpx.URL] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request.url)
        daily = {
            "time": ["2026-12-01", "2026-12-02"],
            "precipitation_sum": [0.0, None],
            "temperature_2m_min": [9.0, 10.0],
            "temperature_2m_max": [25.0, 26.0],
            "relative_humidity_2m_mean": [60, 61],
            "wind_speed_10m_mean": [2.0, None],
            "shortwave_radiation_sum": [15.0, 15.5],
        }
        return httpx.Response(200, json={"daily": daily})

    source = OpenMeteo(client(answer), "https://h.example/a", "https://f.example/f")
    days = source.history(26.4, 80.2, date(2026, 12, 1), date(2026, 12, 2))
    assert days[0].wind_ms == pytest.approx(1.496)
    assert days[1].rain_mm is None
    assert seen[0].params["wind_speed_unit"] == "ms"
    assert seen[0].params["end_date"] == "2026-12-02"


def test_satellite_requests_and_images() -> None:
    grid = make_cells(shape(SQUARE))
    asked: list[tuple[str, Any]] = []

    def answer(request: httpx.Request) -> httpx.Response:
        if "token" in request.url.path:
            return httpx.Response(200, json={"access_token": "t", "expires_in": 600})
        body = json.loads(request.content)
        asked.append((request.url.path, body))
        if "catalog" in request.url.path:
            name = body["collections"][0]
            properties = {"datetime": "2026-12-20T05:30:00Z", "sat:orbit_state": "descending"}
            assert name in ("sentinel-1-grd", "sentinel-2-l2a")
            return httpx.Response(200, json={"features": [{"properties": properties}] * 2})
        radar = body["input"]["data"][0]["type"] == "sentinel-1-grd"
        size = (grid.rows, grid.cols) if radar else (grid.rows, grid.cols, 2)
        out = io.BytesIO()
        tifffile.imwrite(out, np.full(size, 0.25, dtype=np.float32))
        return httpx.Response(200, content=out.getvalue())

    source = Copernicus(client(answer), "id", "secret")
    found = source.find(shape(SQUARE), date(2026, 12, 1), date(2026, 12, 24))
    day = date(2026, 12, 20)
    assert found == [("sentinel-2", day, ""), ("sentinel-1", day, "descending")]
    light, radar = (source.fetch(*item, grid) for item in found)
    assert light is not None and radar is not None
    assert light.bands["ndvi"].shape == (grid.rows, grid.cols)
    assert set(radar.bands) == {"vv_db"}
    request = asked[-1][1]
    assert request["input"]["data"][0]["dataFilter"]["orbitDirection"] == "DESCENDING"
    assert request["input"]["bounds"]["bbox"] == list(grid.bbox)
    assert (request["output"]["width"], request["output"]["height"]) == (grid.cols, grid.rows)


def test_crop_search_keeps_only_trusted_pages() -> None:
    pages = [
        {"name": "FAO", "url": "https://www.fao.org/x", "text": "y" * 9000},
        {"name": "Bad", "url": "https://fao.org.evil.example/x", "snippet": "no"},
        {"name": "Script", "url": "javascript:fao.org", "snippet": "no"},
    ]
    reply = httpx.Response(200, json={"data": {"webPages": {"value": pages}}})
    found = LangSearch(client(lambda _r: reply), "key").search("chickpea")
    assert [p.title for p in found] == ["FAO"]
    assert len(found[0].text) == 2000
    assert not is_trusted("https://notfao.org/")


def test_crop_names_and_questions() -> None:
    assert clean_crop_name("  Pigeon   PEA ") == "pigeon pea"
    assert clean_crop_name("मूंग") == "मूंग"
    for bad in ("a", "wheat; drop", "x" * 61, "9876543210", "www.site.com"):
        with pytest.raises(CropNameInvalid):
            clean_crop_name(bad)
    assert len(build_queries("lentil", "Bihar")) == 4


def test_a_period_over_new_year() -> None:
    period = SowingPeriod(uuid4(), "Bihar", (12, 1), (1, 15), "https://x.in", True)
    assert latest_period(period, date(2026, 3, 1)) == (date(2025, 12, 1), date(2026, 1, 15))
    assert latest_period(period, date(2026, 12, 9)) == (date(2026, 12, 1), date(2026, 12, 9))


def test_locked_values_belong_to_one_user(aws: Any) -> None:
    key = boto3.client("kms", region_name=REGION).create_key()["KeyMetadata"]["KeyId"]
    one, two = uuid4(), uuid4()
    for cipher in (
        EnvelopeCipher(LocalMasterKey(KEY)),
        EnvelopeCipher(KmsMasterKey(key, REGION)),
    ):
        locked = cipher.encrypt(one, "+919876543210")
        assert b"9876" not in locked
        assert cipher.encrypt(one, "+919876543210") != locked
        assert cipher.decrypt(one, locked) == "+919876543210"
        with pytest.raises(Exception):  # noqa: B017 - each key service has its own error
            cipher.decrypt(two, locked)
    with pytest.raises(InvalidTag):
        EnvelopeCipher(LocalMasterKey(KEY)).decrypt(
            two, EnvelopeCipher(LocalMasterKey(KEY)).encrypt(one, "x")
        )


def test_files_and_queue(aws: Any) -> None:
    location = {"LocationConstraint": REGION}
    boto3.client("s3", region_name=REGION).create_bucket(
        Bucket="kshetra-files", CreateBucketConfiguration=location
    )
    files = S3Files("kshetra-files", REGION)
    files.write("fields/1/a", b"one")
    files.write("fields/2/a", b"two")
    files.delete("fields/1/")
    assert files.read("fields/2/a") == b"two"
    with pytest.raises(Exception):  # noqa: B017
        files.read("fields/1/a")
    sqs = boto3.client("sqs", region_name=REGION)
    url = sqs.create_queue(QueueName="q")["QueueUrl"]
    job = uuid4()
    SqsQueue(url, REGION).send(job)
    assert str(job) in sqs.receive_message(QueueUrl=url)["Messages"][0]["Body"]


def test_login_tokens_are_checked(aws: Any) -> None:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    login = CognitoLogin(
        pool_id="pool", client_id="app", client_secret="s", domain="https://login.example",
        base_url="https://app.example", region=REGION,
    )  # fmt: skip

    class Keys:
        def get_signing_key_from_jwt(self, _token: str) -> Any:
            return type("K", (), {"key": key.public_key()})

    login._keys = Keys()  # type: ignore[assignment]
    now = int(datetime.now(UTC).timestamp())
    good = {
        "sub": "abc", "cognito:username": "ram", "aud": "app", "nonce": "n", "token_use": "id",
        "iss": f"https://cognito-idp.{REGION}.amazonaws.com/pool", "iat": now, "exp": now + 60,
    }  # fmt: skip

    def token(**changes: Any) -> str:
        return jwt.encode(good | changes, key, algorithm="RS256")

    assert login.read_token(token(), "n").login_id == "abc"
    for bad in (
        {"nonce": "x"},
        {"aud": "y"},
        {"iss": "z"},
        {"exp": now - 9},
        {"token_use": "access"},
    ):
        with pytest.raises(NotLoggedIn):
            login.read_token(token(**bad), "n")
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    with pytest.raises(NotLoggedIn):
        login.read_token(jwt.encode(good, other, algorithm="RS256"), "n")


ONLINE = {
    "app_env": "pilot", "app_base_url": "https://x.example", "database_host": "h",
    "database_user": "u", "csrf_secret": "c" * 40, "origin_secret": "new",
    "old_origin_secret": "old", "cognito_pool_id": "p", "cognito_client_id": "c",
    "cognito_client_secret": "s", "cognito_domain": "https://d", "job_queue_url": "q",
    "data_bucket": "b", "app_data_key_id": "k",
}  # fmt: skip


def test_online_settings_refuse_local_ones() -> None:
    assert Settings(**ONLINE)
    for bad in (
        {"use_test_weather": True}, {"database_password": "x"}, {"origin_secret": None},
        {"csrf_secret": "short"}, {"app_base_url": "http://x.example"},
    ):  # fmt: skip
        with pytest.raises(ValidationError):
            Settings(**(ONLINE | bad))


def test_the_worker_needs_no_login_secrets() -> None:
    worker = {"program": "worker", "csrf_secret": ""}
    secrets = {k: None for k in ONLINE if k.startswith(("cognito", "origin", "app_data"))}
    assert Settings(**(ONLINE | worker | secrets))
    with pytest.raises(ValidationError):
        Settings(**(ONLINE | worker | {"data_bucket": None}))


def test_online_only_cloudfront_gets_in_and_there_is_no_local_login(world: World) -> None:
    app = TestClient(create_app(Settings(**ONLINE), world.deps), follow_redirects=False)
    assert app.get("/health").status_code == 200
    assert app.get("/api/v1/me").status_code == 403
    for secret in ("new", "old"):
        reply = app.get("/api/v1/me", headers={"X-Origin-Secret": secret})
        assert reply.status_code == 401
    inside = {"X-Origin-Secret": "new"}
    assert app.get("/api/v1/auth/local?state=x", headers=inside).status_code == 404
    assert app.get("/api/v1/docs", headers=inside).status_code == 404
    login = app.get("/api/v1/auth/login", headers=inside)
    cookie = login.headers["set-cookie"].lower()
    assert "secure" in cookie and "httponly" in cookie and "samesite=lax" in cookie


def test_logs_hold_nothing_private() -> None:
    cleaned = clean_log(
        {"phone": "1", "event": "call +91 98765 43210 at 26.41234", "deep": {"csrf_token": "x"}}
    )
    assert "98765" not in str(cleaned) and "26.41" not in str(cleaned)
    assert cleaned["deep"] == {"csrf_token": "[removed]"}


def test_no_agreement_number_under_ten_pairs() -> None:
    pairs = [(float(i), float(i)) for i in range(10)]
    assert rank_agreement(pairs[:9]) is None
    assert rank_agreement(pairs) == 1.0


def test_secrets_come_from_the_parameter_store(aws: Any) -> None:
    ssm = boto3.client("ssm", region_name=REGION)
    for name, value in (("csrf_secret", "s"), ("langsearch_api_key", "unset")):
        ssm.put_parameter(Name=f"/kshetra/api/{name}", Value=value, Type="SecureString")
    assert read_parameters("/kshetra/api/") == {"csrf_secret": "s"}
