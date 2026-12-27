"""Daily weather for the two weeks before a report, from Open-Meteo (CC BY 4.0)."""
from datetime import date, timedelta

import httpx

from ..models import now

RECENT = "https://api.open-meteo.com/v1/forecast"
ARCHIVE = "https://archive-api.open-meteo.com/v1/archive"
DAILY = "temperature_2m_max,temperature_2m_min,relative_humidity_2m_mean,precipitation_sum"


def fetch(lat: float, lon: float, precision: str, visit: date) -> dict:
    start, end = visit - timedelta(days=14), visit - timedelta(days=1)
    recent = (now().date() - start).days <= 90
    r = httpx.get(RECENT if recent else ARCHIVE, timeout=20, params={
        "latitude": lat, "longitude": lon, "daily": DAILY, "timezone": "Asia/Kolkata",
        "start_date": start.isoformat(), "end_date": end.isoformat()})
    r.raise_for_status()
    d = r.json()["daily"]
    days = [{"date": t, "max_c": a, "min_c": b, "humidity": h, "rain_mm": p} for t, a, b, h, p in zip(
        d["time"], d["temperature_2m_max"], d["temperature_2m_min"], d["relative_humidity_2m_mean"],
        d["precipitation_sum"], strict=True)]
    full = [x for x in days if None not in x.values()]
    if len(full) < 7:
        return {"usable": False, "reason": "too_few_days", "retrieved_at": now().isoformat()}
    return {"usable": True, "source": "Open-Meteo " + ("forecast model" if recent else "archive"),
            "location": precision, "from": start.isoformat(), "to": end.isoformat(), "days": days,
            "days_with_data": len(full), "rain_total_mm": round(sum(x["rain_mm"] for x in full), 1),
            "mean_max_c": round(sum(x["max_c"] for x in full) / len(full), 1),
            "mean_humidity": round(sum(x["humidity"] for x in full) / len(full)),
            "retrieved_at": now().isoformat()}
