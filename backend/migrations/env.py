"""Runs migrations as the owner role. The application roles cannot change tables."""

import os

from alembic import context
from sqlalchemy import Connection, create_engine, pool


def run(connection: Connection) -> None:
    context.configure(connection=connection)
    with context.begin_transaction():
        context.run_migrations()


given = context.config.attributes.get("connection")
if given is not None:
    run(given)
elif os.environ.get("MIGRATION_DATABASE_URL"):
    engine = create_engine(os.environ["MIGRATION_DATABASE_URL"], poolclass=pool.NullPool)
    with engine.connect() as connection:
        run(connection)
else:
    # Online: a short-lived IAM token instead of a password.
    from kshetra.adapters.db.engine import make_engine
    from kshetra.config import get_settings

    with make_engine(get_settings()).connect() as connection:
        run(connection)
