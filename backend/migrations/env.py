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
else:
    # Online, the password is a short-lived AWS token in PGPASSWORD. See docs/deploy.md.
    engine = create_engine(os.environ["MIGRATION_DATABASE_URL"], poolclass=pool.NullPool)
    with engine.connect() as connection:
        run(connection)
