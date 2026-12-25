"""The only place that decides which adapter is used. Everything else sees ports."""

from __future__ import annotations

from typing import TYPE_CHECKING

import httpx

from kshetra.adapters.cipher import EnvelopeCipher, KmsMasterKey, LocalMasterKey
from kshetra.adapters.clock import SystemClock
from kshetra.adapters.db.engine import make_engine
from kshetra.adapters.db.work import SqlDatabase
from kshetra.adapters.nothing import NoImages, NoSearch
from kshetra.config import Settings
from kshetra.ports import (
    Cipher,
    CropSearch,
    Deps,
    FileStore,
    JobQueue,
    LoginProvider,
    SatelliteSource,
    WeatherSource,
)

if TYPE_CHECKING:
    from kshetra.worker.jobs import Worker


def _database(s: Settings) -> SqlDatabase:
    return SqlDatabase(make_engine(s), s.centre_name)


def _files(s: Settings) -> FileStore:
    if s.is_local:
        from kshetra.adapters.local.files_queue import FolderFiles

        return FolderFiles(s.local_folder / "files")
    from kshetra.adapters.aws.files_queue import S3Files

    assert s.data_bucket
    return S3Files(s.data_bucket, s.aws_region)


def _queue(s: Settings) -> JobQueue:
    if s.is_local:
        from kshetra.adapters.local.files_queue import NoQueue

        return NoQueue()
    from kshetra.adapters.aws.files_queue import SqsQueue

    assert s.job_queue_url
    return SqsQueue(s.job_queue_url, s.aws_region)


def _cipher(s: Settings) -> Cipher:
    if s.is_local:
        if s.local_data_key is None:
            raise ValueError("LOCAL_DATA_KEY is missing")
        return EnvelopeCipher(LocalMasterKey(s.local_data_key.get_secret_value()))
    assert s.app_data_key_id
    return EnvelopeCipher(KmsMasterKey(s.app_data_key_id, s.aws_region))


def _login(s: Settings) -> LoginProvider:
    if s.is_local:
        from kshetra.adapters.local.login import LocalLogin

        return LocalLogin(s.local_folder, s.app_base_url)
    from kshetra.adapters.aws.cognito import CognitoLogin

    assert s.cognito_pool_id and s.cognito_client_id and s.cognito_domain
    assert s.cognito_client_secret
    return CognitoLogin(
        pool_id=s.cognito_pool_id,
        client_id=s.cognito_client_id,
        client_secret=s.cognito_client_secret.get_secret_value(),
        domain=s.cognito_domain,
        base_url=s.app_base_url,
        region=s.aws_region,
    )


def make_deps(s: Settings) -> Deps:
    """What the API's services use."""
    return Deps(
        db=_database(s),
        queue=_queue(s),
        files=_files(s),
        cipher=_cipher(s),
        login=_login(s),
        clock=SystemClock(),
        max_predictions_per_day=s.max_predictions_per_day,
    )


def _weather(s: Settings, client: httpx.Client) -> WeatherSource:
    if s.use_test_weather:
        from kshetra.adapters.local.made_up import MadeUpWeather

        return MadeUpWeather(SystemClock())
    from kshetra.adapters.weather.open_meteo import OpenMeteo

    return OpenMeteo(client, s.weather_history_url, s.weather_forecast_url)


def _satellite(s: Settings, client: httpx.Client) -> SatelliteSource:
    if s.use_test_weather:
        from kshetra.adapters.local.made_up import MadeUpImages

        return MadeUpImages(SystemClock())
    if not s.copernicus_client_id or s.copernicus_client_secret is None:
        return NoImages()
    from kshetra.adapters.satellite.copernicus import Copernicus

    secret = s.copernicus_client_secret.get_secret_value()
    return Copernicus(client, s.copernicus_client_id, secret)


def _search(s: Settings, client: httpx.Client) -> CropSearch:
    if s.langsearch_api_key is None:
        return NoSearch()
    from kshetra.adapters.search.langsearch import LangSearch

    return LangSearch(client, s.langsearch_api_key.get_secret_value())


def make_worker(s: Settings) -> Worker:
    # Imported here because the API does not need the model or its libraries.
    from kshetra.worker.inputs import InputLoader
    from kshetra.worker.jobs import Worker
    from kshetra.worker.model_files import kms_verifier, load_model
    from kshetra.worker.sources import TIMEOUT_S

    client = httpx.Client(timeout=TIMEOUT_S)
    db = _database(s)
    verify = kms_verifier(s.signing_key_id, s.aws_region) if s.signing_key_id else None
    allow_unsigned = s.is_local or s.allow_unsigned_model
    clock, weather, satellite = SystemClock(), _weather(s, client), _satellite(s, client)
    return Worker(
        db=db,
        queue=_queue(s),
        loader=InputLoader(db, _files(s), clock, weather, satellite),
        search=_search(s, client),
        bundle=load_model(s.model_folder, verify, allow_unsigned),
    )
