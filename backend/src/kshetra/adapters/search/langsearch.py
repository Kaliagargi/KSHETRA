"""Pages about a crop, found with LangSearch. The pages are shown to people, never trusted."""

from __future__ import annotations

from urllib.parse import urlsplit

import httpx

from kshetra.domain.crop_lookup import TRUSTED_SITES
from kshetra.domain.types import SourcePage

URL = "https://api.langsearch.com/v1/web-search"
MAX_TEXT = 2000


class LangSearch:
    def __init__(self, client: httpx.Client, api_key: str) -> None:
        self._client = client
        self._headers = {"Authorization": f"Bearer {api_key}"}

    def search(self, query: str) -> list[SourcePage]:
        body = {
            "query": query,
            "count": 10,
            "freshness": "noLimit",
            "includeDomains": list(TRUSTED_SITES),
            "contents": {"text": {"maxCharacters": MAX_TEXT}},
        }
        reply = self._client.post(URL, json=body, headers=self._headers)
        reply.raise_for_status()
        pages = ((reply.json().get("data") or {}).get("webPages") or {}).get("value") or []
        return [
            SourcePage(
                title=str(p.get("name") or p["url"])[:300],
                url=p["url"],
                text=str(p.get("text") or p.get("snippet") or "")[:MAX_TEXT],
            )
            for p in pages
            if is_trusted(str(p.get("url", "")))
        ]


def is_trusted(url: str) -> bool:
    """The service may ignore the list of sites, so it is checked again here."""
    parts = urlsplit(url)
    host = parts.hostname or ""
    return parts.scheme in ("http", "https") and any(
        host == site or host.endswith(f".{site}") for site in TRUSTED_SITES
    )
