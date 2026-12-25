"""The last answer with recent days and the forecast, kept for each weather square."""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE weather_recent (
            cell text,
            source text,
            fetched_at timestamptz NOT NULL,
            days jsonb NOT NULL,
            PRIMARY KEY (cell, source)
        )""")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON weather_recent TO kshetra_worker")


def downgrade() -> None:
    raise NotImplementedError("migrations only move forward; restore a backup instead")
