"""One transaction per piece of work, with the asking user set for row-level security."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import Connection, Engine, text
from sqlalchemy.exc import OperationalError

from kshetra.adapters.db.crops import SqlCrops
from kshetra.adapters.db.fields import SqlFields
from kshetra.adapters.db.jobs import SqlJobs
from kshetra.adapters.db.people import SqlSessions, SqlUsers
from kshetra.adapters.db.records import SqlRecords
from kshetra.adapters.db.results import SqlResults
from kshetra.domain.errors import StartingUp
from kshetra.domain.types import User


class SqlWork:
    def __init__(self, connection: Connection, centre_name: str) -> None:
        self.users = SqlUsers(connection, centre_name)
        self.sessions = SqlSessions(connection)
        self.fields = SqlFields(connection)
        self.crops = SqlCrops(connection)
        self.jobs = SqlJobs(connection)
        self.results = SqlResults(connection)
        self.records = SqlRecords(connection)


class SqlDatabase:
    def __init__(self, engine: Engine, centre_name: str) -> None:
        self._engine = engine
        self._centre_name = centre_name

    @contextmanager
    def begin(self, user: User | None = None) -> Iterator[SqlWork]:
        try:
            connection = self._engine.connect()
        except OperationalError as error:
            # The database pauses when nobody uses it and needs some seconds to wake.
            raise StartingUp from error
        with connection, connection.begin():
            if user is not None:
                connection.execute(
                    text("SELECT set_config('app.user_id', :id, true)"), {"id": str(user.id)}
                )
            yield SqlWork(connection, self._centre_name)
