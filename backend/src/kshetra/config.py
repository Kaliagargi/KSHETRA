"""All settings, read once. The program refuses to start if one is missing or wrong."""

from __future__ import annotations

import os
from enum import StrEnum
from functools import lru_cache
from pathlib import Path
from typing import Self

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Env(StrEnum):
    LOCAL = "local"
    PILOT = "pilot"


class Program(StrEnum):
    API = "api"
    WORKER = "worker"  # also the daily planner


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore", env_ignore_empty=True)

    app_env: Env
    program: Program = Program.API
    app_base_url: str
    project_name: str = "Kshetra"
    centre_name: str = "Kshetra Demo Research Centre"
    aws_region: str = "ap-south-1"

    database_host: str
    database_port: int = 5432
    database_name: str = "postgres"
    database_user: str
    database_password: SecretStr | None = None  # local only; the pilot has no password
    database_ssl_root_cert: str = "system"
    database_connect_timeout_s: int = 8

    csrf_secret: SecretStr = SecretStr("")
    origin_secret: SecretStr | None = None
    old_origin_secret: SecretStr | None = None

    cognito_pool_id: str | None = None
    cognito_client_id: str | None = None
    cognito_client_secret: SecretStr | None = None
    cognito_domain: str | None = None

    job_queue_url: str | None = None
    data_bucket: str | None = None
    app_data_key_id: str | None = None
    signing_key_id: str | None = None
    local_folder: Path = Path(".local")
    local_data_key: SecretStr | None = None  # local stand-in for the KMS key

    model_folder: Path = Path("models/v0.1")
    allow_unsigned_model: bool = False

    use_test_weather: bool = False
    weather_history_url: str = "https://archive-api.open-meteo.com/v1/archive"
    weather_forecast_url: str = "https://api.open-meteo.com/v1/forecast"
    copernicus_client_id: str | None = None
    copernicus_client_secret: SecretStr | None = None
    langsearch_api_key: SecretStr | None = None

    max_predictions_per_day: int = 10

    @property
    def is_local(self) -> bool:
        return self.app_env is Env.LOCAL

    @model_validator(mode="after")
    def _complete(self) -> Self:
        is_api = self.program is Program.API
        if is_api and len(self.csrf_secret.get_secret_value()) < 32:
            raise ValueError("CSRF_SECRET must have at least 32 characters")
        if self.is_local:
            return self
        needed = ["job_queue_url", "data_bucket"]
        if is_api:
            needed += [
                "origin_secret", "cognito_pool_id", "cognito_client_id",
                "cognito_client_secret", "cognito_domain", "app_data_key_id",
            ]  # fmt: skip
        missing = [n.upper() for n in needed if getattr(self, n) is None]
        if missing:
            raise ValueError(f"missing settings: {', '.join(missing)}")
        if self.database_password or self.local_data_key or self.use_test_weather:
            raise ValueError("local-only settings must not be used online")
        if not self.app_base_url.startswith("https://"):
            raise ValueError("APP_BASE_URL must use https")
        return self


def read_parameters(path: str) -> dict[str, str]:
    """Secrets from AWS Parameter Store: /kshetra/api/csrf_secret becomes csrf_secret.

    A parameter with the text "unset" is one that nobody has filled in yet.
    """
    import boto3

    pages = boto3.client("ssm").get_paginator("get_parameters_by_path")
    found = [
        p for page in pages.paginate(Path=path, WithDecryption=True) for p in page["Parameters"]
    ]
    return {p["Name"].rsplit("/", 1)[1]: p["Value"] for p in found if p["Value"] != "unset"}


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    path = os.environ.get("PARAMETER_PATH")
    return Settings(**(read_parameters(path) if path else {}))  # type: ignore[arg-type]
