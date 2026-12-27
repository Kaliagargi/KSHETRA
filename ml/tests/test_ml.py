"""Checks the parts around training. No model is trained here, and no dataset is downloaded."""
import io
import json

import numpy as np
import pytest
from data import CLASSES, Photos, class_of, index, prepare
from evaluate import choose_cutoff, macro_recall, report
from export import write
from models import Net
from PIL import Image

FOLDERS = ["Bacterial Spot", "Curl Virus", "Cercospora Leaf Spot", "Nutrition Deficiency", "White Spot", "Healthy Leaves"]


def picture(seed, w=320, h=260):
    rough = np.random.default_rng(seed).integers(0, 255, (8, 9, 3), "uint8")
    return Image.fromarray(rough).resize((w, h), Image.Resampling.BICUBIC)


@pytest.fixture
def photos(tmp_path):
    n = 0
    for part in ("train", "test"):
        for f in FOLDERS:
            folder = tmp_path / "Original" / part / f
            folder.mkdir(parents=True)
            for _ in range(10):
                n += 1
                picture(n).save(folder / f"{n}.jpg")
    # The same photo, saved again and smaller, under another part of the published split.
    picture(1).resize((200, 162)).save(tmp_path / "Original" / "test" / "Bacterial Spot" / "copy.jpg")
    extra = tmp_path / "Augmented" / "train" / "Curl Virus"
    extra.mkdir(parents=True)
    picture(999).save(extra / "x.jpg")
    return tmp_path


def test_split_keeps_copies_together_and_skips_augmented(photos, tmp_path):
    rows = index(photos, tmp_path / "out" / "split.json")
    assert len(rows) == 121 and not any("Augmented" in r["path"] for r in rows)
    where = {}
    for r in rows:
        where.setdefault(r["group"], set()).add(r["split"])
    assert all(len(s) == 1 for s in where.values())
    copy = next(r for r in rows if r["path"].endswith("copy.jpg"))
    first = next(r for r in rows if r["path"].endswith("Bacterial Spot/1.jpg"))
    assert copy["group"] == first["group"]
    for c in CLASSES:
        assert {r["split"] for r in rows if r["label"] == c} == {"train", "val", "test"}
    assert rows == index(photos, tmp_path / "again.json")


def test_every_published_class_is_recognised(tmp_path):
    assert [class_of(tmp_path / f / "a.jpg", tmp_path) for f in FOLDERS] == CLASSES
    assert class_of(tmp_path / "other" / "a.jpg", tmp_path) is None


def test_scores():
    truth = np.array([0, 0, 0, 1])
    probs = np.zeros((4, 6))
    probs[[0, 1, 2], 0], probs[3, 0] = [0.9, 0.9, 0.8], 0.5
    probs[3, 1] = 0.4
    assert macro_recall(probs.argmax(1), truth) == 0.5
    cut = choose_cutoff(probs, truth)
    r = report(probs, truth, cut)
    assert 0.5 < cut <= 0.8 and (r["photos"], r["correct"], r["answered"], r["answered_and_correct"]) == (4, 3, 3, 3)


@pytest.mark.parametrize("kind", ["cnn", "dinov2"])
def test_export_runs_in_the_server(kind, tmp_path, monkeypatch, photos):
    """Uses a network with random weights: this checks the file format, not the answers."""
    pytest.importorskip("pydantic_settings")
    from app.config import settings
    from app.providers import baseline
    net = Net(kind, pretrained=False)
    cfg = net.settings()
    write(net, cfg, 0.0, f"{kind}-untrained", tmp_path / "m")
    img = picture(5)
    np.testing.assert_allclose(baseline.prepare(img, cfg)[0], prepare(img, cfg))
    rows = index(photos, tmp_path / "s.json")
    assert Photos(photos, rows, cfg, augment=True)[0][0].shape == (3, 224, 224)
    monkeypatch.setattr(settings, "model_dir", str(tmp_path / "m"))
    data = io.BytesIO()
    img.save(data, "PNG")
    version, out = baseline.predict(data.getvalue())
    assert version == f"{kind}-untrained" and out["cause"] == "unresolved" and set(out["scores"]) == set(CLASSES)
    monkeypatch.setattr(settings, "model_dir", "")
    baseline._load.cache_clear()
    assert json.loads((tmp_path / "m" / "model.json").read_text())["size"] == 224
