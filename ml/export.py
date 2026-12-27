"""Writes model.onnx and model.json for the server. Point MODEL_DIR at the folder.

  python export.py --run runs/cnn --out ../data/model --version cnn-0.1
"""
import argparse
import json
from pathlib import Path

import numpy as np
import onnxruntime
import torch

from data import CLASSES
from evaluate import load


def write(net, cfg: dict, cutoff: float, version: str, out: Path):
    out.mkdir(parents=True, exist_ok=True)
    x = torch.randn(1, 3, cfg["size"], cfg["size"])
    torch.onnx.export(net.eval(), (x,), str(out / "model.onnx"), input_names=["image"], output_names=["logits"],
                      dynamo=True, external_data=False, verbose=False)
    with torch.inference_mode():
        want = net(x).numpy()
    got = onnxruntime.InferenceSession(str(out / "model.onnx"), providers=["CPUExecutionProvider"]).run(
        None, {"image": x.numpy()})[0]
    if not np.allclose(want, got, atol=1e-3):
        raise SystemExit("The exported model gives different answers from the trained one.")
    (out / "model.json").write_text(json.dumps({"version": version, "classes": CLASSES, "min_confidence": cutoff,
                                                **cfg}, indent=1))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--run", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--version", required=True)
    a = p.parse_args()
    net, saved = load(a.run)
    write(net, saved["cfg"], json.loads((a.run / "cutoff.json").read_text()), a.version, a.out)


if __name__ == "__main__":
    main()
