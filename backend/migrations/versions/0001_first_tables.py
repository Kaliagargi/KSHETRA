"""First tables, row-level security, roles and starting crops."""

from pathlib import Path

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

FOLDER = Path(__file__).parent.parent / "sql"


def upgrade() -> None:
    # Straight to the driver: SQLAlchemy would read the % signs in the file as its own.
    driver = op.get_bind().connection.driver_connection
    for name in ("0001_tables.sql", "0001_security.sql", "0001_crops.sql"):
        driver.execute((FOLDER / name).read_text())


def downgrade() -> None:
    raise NotImplementedError("migrations only move forward; restore a backup instead")
