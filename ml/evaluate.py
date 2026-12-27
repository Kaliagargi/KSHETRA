"""Scores a trained baseline. Look at the test part once, after choosing a model on the val part.

  python evaluate.py --data /path/to/originals --run runs/cnn            # val
  python evaluate.py --data /path/to/originals --run runs/cnn --part test
"""
import argparse
import json
from pathlib import Path

import numpy as np
import torch
from torch.utils.data import DataLoader

from data import CLASSES, Photos
from models import Net


def predict(net, root, rows, cfg, batch=32, workers=4, device="cpu") -> tuple[np.ndarray, np.ndarray]:
    net.eval()
    probs, truth = [], []
    with torch.inference_mode():
        for x, y in DataLoader(Photos(root, rows, cfg), batch, num_workers=workers):
            probs.append(net(x.to(device)).softmax(1).cpu().numpy())
            truth.append(y.numpy())
    return np.concatenate(probs), np.concatenate(truth)


def macro_recall(guess: np.ndarray, truth: np.ndarray) -> float:
    """Average over classes, so that a large class cannot hide a small one."""
    return float(np.mean([(guess[truth == c] == c).mean() for c in np.unique(truth)]))


def choose_cutoff(probs: np.ndarray, truth: np.ndarray, target: float = 0.9) -> float:
    """Lowest confidence at which answered photos reach the target accuracy. Below it the model says "unsure"."""
    top, right = probs.max(1), probs.argmax(1) == truth
    for cut in np.arange(30, 100) / 100:
        if (top >= cut).any() and right[top >= cut].mean() >= target:
            return float(cut)
    return 0.99


def report(probs: np.ndarray, truth: np.ndarray, cutoff: float) -> dict:
    guess, sure = probs.argmax(1), probs.max(1) >= cutoff
    table = np.zeros((len(CLASSES), len(CLASSES)), int)
    np.add.at(table, (truth, guess), 1)
    return {"photos": len(truth), "correct": int((guess == truth).sum()),
            "macro_recall": round(macro_recall(guess, truth), 4), "cutoff": cutoff, "answered": int(sure.sum()),
            "answered_and_correct": int((guess == truth)[sure].sum()),
            "per_class": {c: {"photos": int(table[i].sum()), "found": int(table[i, i]), "called_this": int(table[:, i].sum())}
                          for i, c in enumerate(CLASSES)},
            "rows_true_columns_guessed": table.tolist(),
            "limit": "Photos from the Krishna River basin. This says nothing about accuracy in Gujarat."}


def load(run: Path) -> tuple[Net, dict]:
    saved = torch.load(run / "best.pt", map_location="cpu", weights_only=True)
    net = Net(saved["kind"], pretrained=False)
    net.load_state_dict(saved["state"])
    return net.eval(), saved


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--data", type=Path, required=True)
    p.add_argument("--run", type=Path, required=True)
    p.add_argument("--part", choices=["val", "test"], default="val")
    a = p.parse_args()
    net, saved = load(a.run)
    rows = [r for r in json.loads((a.run.parent / "split.json").read_text()) if r["split"] == a.part]
    probs, truth = predict(net, a.data, rows, saved["cfg"])
    if a.part == "val":
        cutoff = choose_cutoff(probs, truth)
        (a.run / "cutoff.json").write_text(json.dumps(cutoff))
    else:
        cutoff = json.loads((a.run / "cutoff.json").read_text())  # chosen on val, never on test
    result = report(probs, truth, cutoff)
    (a.run / f"report-{a.part}.json").write_text(json.dumps(result, indent=1))
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
