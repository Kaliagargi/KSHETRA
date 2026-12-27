"""Finds the original photos, groups near-identical ones and splits the groups.

Dataset: Image Dataset on Chili Leaf Diseases in the Krishna River Basin, v3, CC BY 4.0,
https://doi.org/10.17632/ymt8k9bjkn.3
"""
import hashlib
import json
import re
from pathlib import Path

import numpy as np
import torch
from PIL import Image, ImageOps

CLASSES = ["bacterial_spot", "curl_virus", "cercospora_leaf_spot", "nutrition_deficiency", "white_spot", "healthy_leaves"]
SHARES = {"train": 0.70, "val": 0.15, "test": 0.15}
NEAR = 4  # photos whose 64-bit fingerprints differ in at most this many bits count as the same photo


def class_of(path: Path, root: Path) -> str | None:
    """The class named by the closest folder above the photo."""
    for part in reversed(path.relative_to(root).parts[:-1]):
        name = re.sub(r"[^a-z]+", "_", part.lower()).strip("_")
        for c in CLASSES:
            if name.startswith(c) or c.startswith(name) and len(name) >= 5:
                return c
    return None


def fingerprint(img: Image.Image) -> np.ndarray:
    small = np.asarray(img.convert("L").resize((9, 8), Image.Resampling.BOX), "i2")
    return (small[:, 1:] > small[:, :-1]).ravel()


def find(root: Path) -> list[dict]:
    """Original photos only. Anything in a folder or file marked as augmented is left out."""
    rows, unknown = [], 0
    for path in sorted(p for p in root.rglob("*") if p.suffix.lower() in (".jpg", ".jpeg", ".png")):
        if "aug" in str(path.relative_to(root)).lower():
            continue
        label = class_of(path, root)
        if label is None:
            unknown += 1
            continue
        with Image.open(path) as img:
            rows.append({"path": str(path.relative_to(root)), "label": label, "print": fingerprint(img)})
    if unknown:
        print(f"Left out {unknown} photos whose folder does not name a known class.")
    return rows


def group(rows: list[dict]) -> None:
    """Give near-identical photos one group number, so that they always land in the same split."""
    prints = np.stack([r["print"] for r in rows])
    parent = list(range(len(rows)))

    def top(i):
        while parent[i] != i:
            parent[i] = i = parent[parent[i]]
        return i

    for i in range(len(rows)):
        for j in np.flatnonzero((prints[i + 1:] != prints[i]).sum(1) <= NEAR) + i + 1:
            parent[top(int(j))] = top(i)
    for i, r in enumerate(rows):
        r["group"] = top(i)
        del r["print"]


def split(rows: list[dict]) -> None:
    """Class by class, fill test, then val, then train. The order depends only on the photo names."""
    groups: dict[int, list[dict]] = {}
    for r in rows:
        groups.setdefault(r["group"], []).append(r)
    order = sorted(groups.values(), key=lambda g: hashlib.sha256(min(r["path"] for r in g).encode()).hexdigest())
    for c in CLASSES:
        mine = [g for g in order if g[0]["label"] == c]
        total, done = sum(map(len, mine)), 0
        for g in mine:
            part = ("test" if done < SHARES["test"] * total
                    else "val" if done < (SHARES["test"] + SHARES["val"]) * total else "train")
            for r in g:
                r["split"] = part
            done += len(g)


def index(root: Path, out: Path) -> list[dict]:
    rows = find(root)
    if not rows:
        raise SystemExit(f"No original photos found under {root}")
    group(rows)
    split(rows)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(rows, indent=1))
    return rows


def open_photo(path: Path) -> Image.Image:
    with Image.open(path) as img:
        return ImageOps.exif_transpose(img).convert("RGB")


def prepare(img: Image.Image, cfg: dict) -> np.ndarray:
    """Must stay the same as prepare() in backend/app/providers/baseline.py. A test compares them."""
    size, resize = cfg["size"], cfg["resize"]
    scale = resize / min(img.size)
    img = img.convert("RGB").resize((round(img.width * scale), round(img.height * scale)), Image.Resampling.BICUBIC)
    left, top = (img.width - size) // 2, (img.height - size) // 2
    x = np.asarray(img.crop((left, top, left + size, top + size)), "f4") / 255
    return ((x - np.float32(cfg["mean"])) / np.float32(cfg["std"])).transpose(2, 0, 1)


class Photos(torch.utils.data.Dataset):
    def __init__(self, root: Path, rows: list[dict], cfg: dict, augment: bool = False):
        from torchvision.transforms import v2
        self.root, self.rows, self.cfg = root, rows, cfg
        # Colour is changed only a little, because yellowing is one of the signs being learned.
        self.change = v2.Compose([
            v2.RandomResizedCrop(cfg["resize"], scale=(0.6, 1), antialias=True), v2.RandomHorizontalFlip(),
            v2.RandomVerticalFlip(), v2.RandomRotation(20), v2.ColorJitter(0.2, 0.2, 0.1)]) if augment else None

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, i):
        img = open_photo(self.root / self.rows[i]["path"])
        if self.change:
            img = self.change(img)
        return torch.from_numpy(prepare(img, self.cfg)), CLASSES.index(self.rows[i]["label"])
