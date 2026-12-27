"""Runs the image baseline if a trained one has been installed. None ships with this repository."""
import io
import json
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image

from ..config import settings


@lru_cache
def _load(folder: str):
    import onnxruntime
    info = json.loads((Path(folder) / "model.json").read_text())
    return onnxruntime.InferenceSession(str(Path(folder) / "model.onnx"), providers=["CPUExecutionProvider"]), info


def available() -> bool:
    return bool(settings.model_dir) and (Path(settings.model_dir) / "model.onnx").exists()


def prepare(img: Image.Image, info: dict) -> np.ndarray:
    """Same steps as ml/data.py: shorter side to `resize`, centre crop to `size`, normalise."""
    size, resize = info["size"], info["resize"]
    scale = resize / min(img.size)
    img = img.convert("RGB").resize((round(img.width * scale), round(img.height * scale)), Image.Resampling.BICUBIC)
    left, top = (img.width - size) // 2, (img.height - size) // 2
    x = np.asarray(img.crop((left, top, left + size, top + size)), "f4") / 255
    return ((x - np.float32(info["mean"])) / np.float32(info["std"])).transpose(2, 0, 1)[None]


def predict(data: bytes) -> tuple[str, dict]:
    session, info = _load(settings.model_dir)
    logits = session.run(None, {"image": prepare(Image.open(io.BytesIO(data)), info)})[0][0].astype("f8")
    p = np.exp(logits - logits.max())
    p /= p.sum()
    order = np.argsort(-p)
    sure = p[order[0]] >= info["min_confidence"]
    return info["version"], {
        "symptom_class": info["classes"][order[0]] if sure else "unsure",
        "scores": {info["classes"][i]: round(float(p[i]), 3) for i in order},
        "cause": "unresolved",
        "limit": "Trained on leaf photos from the Krishna River basin. It has no thrips or mite class.",
    }
