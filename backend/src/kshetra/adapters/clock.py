from __future__ import annotations

from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

INDIA = ZoneInfo("Asia/Kolkata")


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)

    def today_india(self) -> date:
        return self.now().astimezone(INDIA).date()
