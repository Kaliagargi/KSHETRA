"""Trains one baseline. Nothing in this repository runs it for you.

  python train.py --data /path/to/originals --model cnn
  python train.py --data /path/to/originals --model dinov2
"""
import argparse
import json
from collections import Counter
from pathlib import Path

import torch
from torch import nn
from torch.utils.data import DataLoader

from data import CLASSES, Photos, index
from evaluate import macro_recall, predict
from models import Net


def class_weights(rows) -> torch.Tensor:
    n = Counter(r["label"] for r in rows)
    missing = [c for c in CLASSES if not n[c]]
    if missing:
        raise SystemExit(f"No training photos for: {', '.join(missing)}")
    return torch.tensor([len(rows) / (len(CLASSES) * n[c]) for c in CLASSES])


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--data", type=Path, required=True)
    p.add_argument("--model", choices=["cnn", "dinov2"], required=True)
    p.add_argument("--epochs", type=int, default=25)
    p.add_argument("--batch", type=int, default=32)
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--out", type=Path, default=Path("runs"))
    a = p.parse_args()
    torch.manual_seed(a.seed)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    rows = index(a.data, a.out / "split.json")
    part = {s: [r for r in rows if r["split"] == s] for s in ("train", "val")}
    net = Net(a.model, pretrained=True).to(device)
    cfg = net.settings()
    loader = DataLoader(Photos(a.data, part["train"], cfg, augment=True), a.batch, shuffle=True,
                        num_workers=a.workers, drop_last=True)
    loss_of = nn.CrossEntropyLoss(class_weights(part["train"]).to(device), label_smoothing=0.05)
    groups = [{"params": net.head.parameters(), "lr": 1e-3}]
    if a.model == "cnn":
        groups.append({"params": net.body.parameters(), "lr": 2e-4})
    opt = torch.optim.AdamW(groups, weight_decay=0.02)
    plan = torch.optim.lr_scheduler.CosineAnnealingLR(opt, a.epochs * len(loader))
    best, log, folder = -1.0, [], a.out / a.model
    folder.mkdir(parents=True, exist_ok=True)
    for epoch in range(a.epochs):
        net.train()
        for x, y in loader:
            opt.zero_grad()
            loss = loss_of(net(x.to(device)), y.to(device))
            loss.backward()
            opt.step()
            plan.step()
        probs, truth = predict(net, a.data, part["val"], cfg, a.batch, a.workers, device)
        score = macro_recall(probs.argmax(1), truth)
        log.append({"epoch": epoch + 1, "last_loss": round(loss.item(), 4), "val_macro_recall": round(score, 4)})
        print(log[-1])
        if score > best:
            best = score
            torch.save({"kind": a.model, "state": net.state_dict(), "cfg": cfg, "seed": a.seed}, folder / "best.pt")
    (folder / "log.json").write_text(json.dumps(log, indent=1))


if __name__ == "__main__":
    main()
