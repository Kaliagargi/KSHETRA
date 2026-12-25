"""Connections. Each one is opened when needed and closed after, so the database can sleep."""

from __future__ import annotations

from typing import Any

import boto3
from sqlalchemy import URL, Engine, create_engine, event
from sqlalchemy.pool import NullPool

from kshetra.config import Settings


def make_engine(settings: Settings) -> Engine:
    connect_args: dict[str, Any] = {
        "connect_timeout": settings.database_connect_timeout_s,
        "options": "-c statement_timeout=20000",
    }
    if not settings.is_local:
        connect_args |= {
            "sslmode": "verify-full",
            "sslrootcert": settings.database_ssl_root_cert,
        }
    password = settings.database_password
    url = URL.create(
        "postgresql+psycopg",
        username=settings.database_user,
        password=password.get_secret_value() if password else None,
        host=settings.database_host,
        port=settings.database_port,
        database=settings.database_name,
    )
    engine = create_engine(url, poolclass=NullPool, connect_args=connect_args)
    if not settings.is_local:
        _use_iam_token(engine, settings)
    return engine


def _use_iam_token(engine: Engine, settings: Settings) -> None:
    """A fresh AWS login token for every connection; it lives 15 minutes."""
    rds = boto3.client("rds", region_name=settings.aws_region)

    @event.listens_for(engine, "do_connect")
    def add_token(_dialect: Any, _record: Any, _args: Any, params: dict[str, Any]) -> None:
        params["password"] = rds.generate_db_auth_token(
            DBHostname=settings.database_host,
            Port=settings.database_port,
            DBUsername=settings.database_user,
        )
