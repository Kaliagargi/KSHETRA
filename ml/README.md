# Image baseline

**Nothing has been trained.** This folder holds the code to train and compare two image models when the
team decides to. Until then the app runs without an image model and says nothing about it to growers.

The two models are a small CNN (MobileNetV3) and a frozen DINOv2 encoder with a small classifier.

## Data

[Chilli leaf photos from the Krishna River basin, v3](https://data.mendeley.com/datasets/ymt8k9bjkn/3)
(CC BY 4.0). The page lists 1,856 original photos in six classes: bacterial spot, curl virus, cercospora
leaf spot, nutrition deficiency, white spot and healthy leaves.

- There is **no thrips class and no mite class**, so a model trained on it cannot tell those causes apart.
  The app always shows the cause as unresolved.
- `data.py` uses original photos only and ignores any path containing "aug".
- Near-identical photos stay in one split. The published split is not used, because it has not been
  checked for copies. Different photos of one plant cannot be recognised, so scores may still be too high.

## Steps

```bash
pip install -r requirements.txt
python train.py --data /path/to/originals --model cnn
python train.py --data /path/to/originals --model dinov2
python evaluate.py --data /path/to/originals --run runs/cnn       # val: also sets the "unsure" cut-off
python evaluate.py --data /path/to/originals --run runs/cnn --part test   # once, for the chosen model
python export.py --run runs/cnn --out ../data/model --version cnn-0.1
```

Then set `MODEL_DIR` for the server and the worker. Training downloads starting weights from Hugging Face.

`pytest` checks the split, the scores and the file format with random pictures and untrained networks.
The training loop itself has not been run yet.
