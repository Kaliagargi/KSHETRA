from alembic import context

from app import models  # noqa: F401
from app.db import Base, engine

KEEP = set(Base.metadata.tables)


def ours(obj, name, type_, reflected, compare_to):
    """PostGIS adds tables of its own. Leave them alone."""
    if type_ == "table":
        return name in KEEP
    return not (type_ == "index" and name.startswith("idx_") and name.endswith("_geom"))


with engine.connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata, include_object=ours)
    with context.begin_transaction():
        context.run_migrations()
