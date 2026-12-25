"""What is asked on the web about a crop. Nothing about the farmer or field is ever included."""

from __future__ import annotations

import re
import unicodedata

from kshetra.domain.errors import CropNameInvalid

MAX_LENGTH = 60
TRUSTED_SITES = ("fao.org", "icar.org.in", "icar.gov.in", "vikaspedia.in", "icrisat.org")


def clean_crop_name(text: str) -> str:
    """Letters, spaces, brackets and hyphens in any script; everything else is refused."""
    name = re.sub(r"\s+", " ", unicodedata.normalize("NFC", text)).strip().lower()
    letters = [c for c in name if unicodedata.category(c)[0] in "LM"]
    allowed = all(unicodedata.category(c)[0] in "LM" or c in " -()" for c in name)
    if not 2 <= len(name) <= MAX_LENGTH or len(letters) < 2 or not allowed:
        raise CropNameInvalid
    return name


def build_queries(crop_name: str, state: str | None = None) -> list[str]:
    name = clean_crop_name(crop_name)
    queries = [
        f"{name} crop coefficient Kc initial mid end FAO-56",
        f"{name} growth stages days initial development mid late season India",
        f"{name} effective root depth soil water depletion fraction irrigation",
    ]
    if state:
        queries.append(f"{name} sowing time {state} India")
    return queries
