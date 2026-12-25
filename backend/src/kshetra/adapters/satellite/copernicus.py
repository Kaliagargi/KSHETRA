"""Sentinel-1 radar and Sentinel-2 light images, cut to one field, from Copernicus."""

from __future__ import annotations

import io
import time
from datetime import date
from typing import Any

import httpx
import numpy as np
import tifffile
from shapely.geometry import Polygon
from soil_model.patches import CellGrid
from soil_model.types import SceneValues

TOKEN_URL = (
    "https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token"
)
API = "https://sh.dataspace.copernicus.eu"
COLLECTIONS = {"sentinel-1": "sentinel-1-grd", "sentinel-2": "sentinel-2-l2a"}
MAX_CLOUD_PCT = 80  # over the whole image; the field itself is checked after the download

# SCL classes kept: 2 dark, 4 plants, 5 bare soil, 6 water, 7 unclassified.
LIGHT_SCRIPT = """//VERSION=3
function setup() {
  return {input: [{bands: ["B04", "B08", "B11", "SCL", "dataMask"]}],
          output: {bands: 2, sampleType: "FLOAT32"}};
}
function evaluatePixel(s) {
  if (s.dataMask == 0 || [2, 4, 5, 6, 7].indexOf(s.SCL) < 0) return [NaN, NaN];
  return [(s.B08 - s.B11) / (s.B08 + s.B11), (s.B08 - s.B04) / (s.B08 + s.B04)];
}"""
RADAR_SCRIPT = """//VERSION=3
function setup() {
  return {input: [{bands: ["VV", "dataMask"]}], output: {bands: 1, sampleType: "FLOAT32"}};
}
function evaluatePixel(s) {
  if (s.dataMask == 0 || s.VV <= 0) return [NaN];
  return [10 * Math.log(s.VV) / Math.LN10];
}"""


class Copernicus:
    def __init__(self, client: httpx.Client, client_id: str, client_secret: str) -> None:
        self._client = client
        self._login = {"client_id": client_id, "client_secret": client_secret}
        self._token = ""
        self._expires = 0.0

    def _headers(self) -> dict[str, str]:
        if time.monotonic() > self._expires:
            form = {"grant_type": "client_credentials", **self._login}
            reply = self._client.post(TOKEN_URL, data=form)
            reply.raise_for_status()
            body = reply.json()
            self._token = body["access_token"]
            self._expires = time.monotonic() + int(body["expires_in"]) - 60
        return {"Authorization": f"Bearer {self._token}"}

    def find(self, boundary: Polygon, first: date, last: date) -> list[tuple[str, date, str]]:
        """Newest first. Several tiles of one day count as one image."""
        found = set()
        for satellite, collection in COLLECTIONS.items():
            body: dict[str, Any] = {
                "bbox": [round(v, 5) for v in boundary.bounds],
                "datetime": f"{first}T00:00:00Z/{last}T23:59:59Z",
                "collections": [collection],
                "limit": 100,
            }
            if satellite == "sentinel-2":
                body["filter"] = f"eo:cloud_cover <= {MAX_CLOUD_PCT}"
            reply = self._client.post(
                f"{API}/catalog/v1/search", json=body, headers=self._headers()
            )
            reply.raise_for_status()
            for item in reply.json()["features"]:
                properties = item["properties"]
                day = date.fromisoformat(properties["datetime"][:10])
                direction = (
                    properties.get("sat:orbit_state", "") if satellite == "sentinel-1" else ""
                )
                found.add((satellite, day, direction))
        return sorted(found, key=lambda x: (x[1], x[0]), reverse=True)

    def fetch(
        self, satellite: str, day: date, direction: str, grid: CellGrid
    ) -> SceneValues | None:
        """Values on exactly the field's cells; None when the image has nothing here."""
        reply = self._client.post(
            f"{API}/process/v1",
            json=build_request(satellite, day, direction, grid),
            headers=self._headers() | {"Accept": "image/tiff"},
        )
        reply.raise_for_status()
        return read_image(reply.content, satellite, day, direction, grid)


def build_request(satellite: str, day: date, direction: str, grid: CellGrid) -> dict[str, Any]:
    radar = satellite == "sentinel-1"
    data_filter: dict[str, Any] = {
        "timeRange": {"from": f"{day}T00:00:00Z", "to": f"{day}T23:59:59Z"}
    }
    data: dict[str, Any] = {"type": COLLECTIONS[satellite], "dataFilter": data_filter}
    if radar:
        data_filter |= {"acquisitionMode": "IW", "polarization": "DV", "resolution": "HIGH"}
        if direction:
            data_filter["orbitDirection"] = direction.upper()
        data["processing"] = {
            "backCoeff": "GAMMA0_TERRAIN",
            "orthorectify": "true",
            "demInstance": "COPERNICUS_30",
        }
    return {
        "input": {
            "bounds": {
                "bbox": list(grid.bbox),
                "properties": {"crs": f"http://www.opengis.net/def/crs/EPSG/0/{grid.epsg}"},
            },
            "data": [data],
        },
        "output": {
            "width": grid.cols,
            "height": grid.rows,
            "responses": [{"identifier": "default", "format": {"type": "image/tiff"}}],
        },
        "evalscript": RADAR_SCRIPT if radar else LIGHT_SCRIPT,
    }


def read_image(
    content: bytes, satellite: str, day: date, direction: str, grid: CellGrid
) -> SceneValues | None:
    values = np.asarray(tifffile.imread(io.BytesIO(content)), dtype=np.float64)
    values = values.reshape(grid.rows, grid.cols, -1)
    if np.isnan(values).all():
        return None
    names = ("vv_db",) if satellite == "sentinel-1" else ("ndmi", "ndvi")
    bands = {name: values[:, :, i] for i, name in enumerate(names)}
    return SceneValues(day, satellite, direction or None, bands)
