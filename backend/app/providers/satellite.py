"""Greenness (NDVI) of a mapped plot from Sentinel-2, read from the public Sentinel-2 COG archive on AWS.

The result can say that a plot's greenness changed. It cannot say why, and it is held back whenever
the pictures are old, cloudy or too small to be trusted.
"""
import re
from datetime import date, timedelta

import httpx
import mgrs
import numpy as np
import rasterio
from rasterio.features import geometry_mask
from rasterio.warp import transform_geom
from rasterio.windows import Window, from_bounds
from shapely.geometry import mapping, shape

from ..models import now

BUCKET = "https://sentinel-cogs.s3.us-west-2.amazonaws.com"
CLEAR = (4, 5)  # vegetation and bare soil in the scene classification
MIN_PIXELS = 8
MIN_CLEAR_SHARE = 0.7
STALE_DAYS = 15
LOOK_BACK_DAYS = 60
MAX_AGE_GAP_DAYS = 30  # earlier picture must show the crop at a comparable age
MIN_CROP_AGE_DAYS = 20
GDAL = {"GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR", "CPL_VSIL_CURL_ALLOWED_EXTENSIONS": ".tif",
        "GDAL_HTTP_TIMEOUT": "20", "GDAL_HTTP_MAX_RETRY": "2"}


def scenes(lat: float, lon: float, last: date, client: httpx.Client) -> list[tuple[date, str]]:
    """Newest first, one scene for each day."""
    tile = mgrs.MGRS().toMGRS(lat, lon, MGRSPrecision=0)
    zone, band, square = re.fullmatch(r"(\d+)(\w)(\w\w)", tile).groups()
    first, found = last - timedelta(days=LOOK_BACK_DAYS), {}
    month = last.replace(day=1)
    while month >= first.replace(day=1):
        prefix = f"sentinel-s2-l2a-cogs/{int(zone)}/{band}/{square}/{month.year}/{month.month}/"
        r = client.get(BUCKET, params={"list-type": 2, "delimiter": "/", "prefix": prefix})
        r.raise_for_status()
        for name in sorted(re.findall(re.escape(prefix) + r"(S2\w+)/<", r.text)):
            day = date.fromisoformat(name.split("_")[2])
            if first <= day <= last:
                found[day] = prefix + name  # a later processing run replaces an earlier one
        month = (month - timedelta(days=1)).replace(day=1)
    return sorted(found.items(), reverse=True)


def _read(path: str, geom: dict, shape_like=None):
    """Pixels of one band around the plot, and which of them lie fully inside it."""
    with rasterio.open(f"/vsicurl/{BUCKET}/{path}") as src:
        plot = shape(transform_geom("EPSG:4326", src.crs, geom))
        # Leave out a 10 m strip along the edge, where pixels mix with the neighbour's field.
        inner = plot.buffer(-10)
        box = from_bounds(*plot.bounds, transform=src.transform)
        c0, r0 = int(box.col_off), int(box.row_off)
        win = Window(c0, r0, int(box.col_off + box.width) + 1 - c0, int(box.row_off + box.height) + 1 - r0)
        out = shape_like or (win.height, win.width)
        data = src.read(1, window=win, out_shape=out, resampling=rasterio.enums.Resampling.nearest)
        if inner.is_empty:
            return data, np.zeros(out, bool)
        grid = src.window_transform(win) * rasterio.Affine.scale(win.width / out[1], win.height / out[0])
        return data, geometry_mask([mapping(inner)], out, grid, invert=True)


def _scl_on_grid(path: str, red_path: str, geom: dict):
    """Scene classes (20 m) sampled at the centre of every 10 m pixel of the plot."""
    with rasterio.open(f"/vsicurl/{BUCKET}/{red_path}") as red, rasterio.open(f"/vsicurl/{BUCKET}/{path}") as scl:
        plot = shape(transform_geom("EPSG:4326", red.crs, geom))
        box = from_bounds(*plot.bounds, transform=red.transform)
        c0, r0 = int(box.col_off), int(box.row_off)
        w, h = int(box.col_off + box.width) + 1 - c0, int(box.row_off + box.height) + 1 - r0
        # Both grids start at the same corner, so a 10 m pixel (r, c) lies in 20 m pixel (r // 2, c // 2).
        win = Window(c0 // 2, r0 // 2, (c0 + w - 1) // 2 - c0 // 2 + 1, (r0 + h - 1) // 2 - r0 // 2 + 1)
        coarse = scl.read(1, window=win)
        rows = (np.arange(r0, r0 + h) // 2) - r0 // 2
        cols = (np.arange(c0, c0 + w) // 2) - c0 // 2
        return coarse[np.ix_(rows, cols)]


def reading(path: str, day: date, geom: dict, client: httpx.Client) -> dict:
    red, inside = _read(f"{path}/B04.tif", geom)
    total = int(inside.sum())
    out = {"date": day.isoformat(), "scene": path.rsplit("/", 1)[1], "pixels_inside": total}
    if total < MIN_PIXELS:
        return out | {"usable": False, "reason": "plot_too_small"}
    clear = inside & np.isin(_scl_on_grid(f"{path}/SCL.tif", f"{path}/B04.tif", geom), CLEAR) & (red > 0)
    used = int(clear.sum())
    out["usable_pixels"] = used
    if used < MIN_PIXELS or used < MIN_CLEAR_SHARE * total:
        return out | {"usable": False, "reason": "cloudy"}
    nir, _ = _read(f"{path}/B08.tif", geom)
    info = client.get(f"{BUCKET}/{path}/{path.rsplit('/', 1)[1]}.json")
    info.raise_for_status()
    # Scenes since January 2022 carry a fixed offset. The archive says whether it was already removed.
    props = info.json()["properties"]
    newer = str(props.get("s2:processing_baseline", "00.00")) >= "04.00"
    offset = 1000 if newer and not props.get("earthsearch:boa_offset_applied") else 0
    r, n = red[clear].astype("f4") - offset, nir[clear].astype("f4") - offset
    ndvi = (n - r) / np.maximum(n + r, 1)
    return out | {"usable": True, "ndvi": round(float(np.clip(np.median(ndvi), -1, 1)), 3)}


def fetch(geom: dict, visit: date, planted_on: date | None) -> dict:
    point = shape(geom).centroid
    base = {"source": "Copernicus Sentinel-2 L2A", "retrieved_at": now().isoformat()}
    current, earlier, skipped = None, None, []
    with httpx.Client(timeout=20) as client, rasterio.Env(**GDAL):
        for day, path in scenes(point.y, point.x, visit, client):
            if current is None and (visit - day).days > STALE_DAYS:
                break
            got = reading(path, day, geom, client)
            if got.get("reason") == "plot_too_small":
                return base | {"usable": False, "reason": "plot_too_small", "pixels_inside": got["pixels_inside"]}
            if not got["usable"]:
                skipped.append({"date": got["date"], "reason": got["reason"]})
            elif current is None:
                current = got
                if planted_on is None:
                    break
            elif (date.fromisoformat(current["date"]) - day).days >= 10:
                earlier = got
                break
    if current is None:
        return base | {"usable": False, "reason": "no_recent_clear_picture", "skipped": skipped}
    out = base | {"usable": True, "current": current, "earlier": None, "change": None, "skipped": skipped}
    if planted_on is None:
        return out | {"no_comparison": "planting_date_unknown"}
    if earlier:
        ages = [(date.fromisoformat(x["date"]) - planted_on).days for x in (current, earlier)]
        current["crop_age_days"], earlier["crop_age_days"] = ages
        if ages[1] < MIN_CROP_AGE_DAYS or ages[0] - ages[1] > MAX_AGE_GAP_DAYS:
            return out | {"no_comparison": "crop_age_differs"}
        return out | {"earlier": earlier, "change": round(current["ndvi"] - earlier["ndvi"], 3)}
    return out | {"no_comparison": "no_earlier_clear_picture"}
