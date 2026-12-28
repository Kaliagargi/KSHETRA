"""A separate field test: farmers' own chilli photos from Digital Green's Farmer.Chat. Never train on it.

  python field.py --data /path/to/Crop_Disease_Images                   # list the photos and what experts said
  python field.py --data /path/to/Crop_Disease_Images --run runs/cnn    # and show what a trained model says
  ... --marks marked.csv    # also compare with a reviewer's marks: the manifest with observed_feature filled in

Dataset: https://huggingface.co/datasets/DigiGreen/Crop_Disease_Images, CC BY 4.0, credit Digital Green.
"""
import argparse
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path

from data import CLASSES, fingerprint, group, open_photo

VERSION = "2b18be861bddeb525c83cf2d7e07eb7f649dfed9"
CROPS = {"chilli", "chili"}
PESTS = {"Thrips", "Mites"}
VIRUS = "Leaf Curl Virus"
MARKS = ("visible curl", "no visible curl", "unclear")
COLUMNS = ["source", "version", "original_id", "file_hash", "source_label", "observed_feature", "original_group",
           "farm_group", "consent_or_licence", "attribution", "split", "exclusion_reason"]


def kind_of(opinions: list[frozenset]) -> str:
    """What the experts named, in the terms that matter for leaf curl. Different opinions are kept as such."""
    if len(set(opinions)) > 1:
        return "experts_differ"
    named = opinions[0]
    if named == {"Healthy"}:
        return "healthy"
    if VIRUS in named:
        return "virus_with_others" if len(named) > 1 else "virus_only"
    return "thrips_or_mites_no_virus" if named & PESTS else "other"


def photos(root: Path) -> list[dict]:
    """One row for each photo. All opinions on a photo and on its near-identical copies are read together."""
    said: dict[str, list[frozenset]] = {}
    with (root / "annotations.csv").open(encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            if r["crop"].strip().lower() in CROPS:
                said.setdefault(r["image_file"], []).append(
                    frozenset(d.strip() for d in r["diagnosis"].split(";") if d.strip()))
    if not said:
        raise SystemExit("No chilli photos in annotations.csv")
    rows = [{"path": p, "opinions": o, "print": fingerprint(open_photo(root / p))} for p, o in sorted(said.items())]
    group(rows)
    together: dict[int, list[frozenset]] = {}
    for r in rows:
        together.setdefault(r["group"], []).extend(r["opinions"])
    seen = set()
    for r in rows:
        r["kind"], r["copy"] = kind_of(together[r["group"]]), r["group"] in seen
        seen.add(r["group"])
    return rows


def write_manifest(root: Path, rows: list[dict], out: Path) -> None:
    """observed_feature stays empty until a reviewer has looked for visible curl."""
    with out.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, COLUMNS)
        w.writeheader()
        for r in rows:
            w.writerow({"source": "DigiGreen/Crop_Disease_Images", "version": VERSION, "original_id": r["path"],
                        "file_hash": hashlib.sha256((root / r["path"]).read_bytes()).hexdigest(),
                        "source_label": " | ".join("; ".join(sorted(o)) for o in r["opinions"]),
                        "original_group": f"dg-{r['group']:03d}", "farm_group": "unknown",
                        "consent_or_licence": "CC BY 4.0", "attribution": "Digital Green, Farmer.Chat",
                        "split": "field_test", "exclusion_reason": "near-identical copy" if r["copy"] else ""})


def read_marks(path: Path, rows: list[dict]) -> dict[str, str]:
    """The reviewer's mark for each photo. Stops if a photo is missing or a mark is not one of the three."""
    with path.open(encoding="utf-8-sig", newline="") as f:
        marks = {r["original_id"]: r["observed_feature"].strip() for r in csv.DictReader(f)}
    wrong = [r["path"] for r in rows if marks.get(r["path"]) not in MARKS]
    if wrong:
        raise SystemExit(f"{len(wrong)} photos have no valid mark, first {wrong[0]}. Use: {', '.join(MARKS)}")
    return marks


def table(kinds: list[str], guesses: list[str]) -> dict:
    out: dict[str, Counter] = {}
    for k, g in zip(kinds, guesses, strict=True):
        out.setdefault(k, Counter())[g] += 1
    return {k: dict(c.most_common()) for k, c in sorted(out.items())}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--data", type=Path, required=True)
    p.add_argument("--run", type=Path)
    p.add_argument("--marks", type=Path)
    p.add_argument("--out", type=Path, default=Path("runs"))
    a = p.parse_args()
    rows = photos(a.data)
    a.out.mkdir(parents=True, exist_ok=True)
    write_manifest(a.data, rows, a.out / "field-manifest.csv")
    once = [r for r in rows if not r["copy"]]
    marks = read_marks(a.marks, rows) if a.marks else None
    print(json.dumps({"photos": len(rows), "without_copies": len(once),
                      "experts_named": dict(Counter(r["kind"] for r in once).most_common())}, indent=1))
    if marks:
        print(json.dumps({"reviewer_marked": dict(Counter(marks[r["path"]] for r in once).most_common())}, indent=1))
    if not a.run:
        return
    from evaluate import load, predict
    net, saved = load(a.run)
    cutoff = json.loads((a.run / "cutoff.json").read_text())
    # predict() wants a label, which these photos do not have. It gets a stand-in, and the answer is not used.
    probs, _ = predict(net, a.data, [{"path": r["path"], "label": CLASSES[0]} for r in once], saved["cfg"])
    kinds = [r["kind"] for r in once]
    guesses = [CLASSES[i] for i in probs.argmax(1)]
    result = {"photos": len(once), "cutoff": cutoff,
              "experts_named_then_model_said": table(kinds, guesses),
              "with_unsure": table(kinds, [g if s >= cutoff else "unsure" for g, s in zip(guesses, probs.max(1), strict=True)]),
              "limit": "Expert opinions from photos, not tested plants. The model has no thrips or mite class, "
                       "so this shows how it behaves on field photos. It is not an accuracy figure."}
    if marks:
        result["reviewer_marked_then_model_said"] = table([marks[r["path"]] for r in once], guesses)
    (a.run / "report-field.json").write_text(json.dumps(result, indent=1))
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
