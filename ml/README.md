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

## Field test

[Digital Green's Farmer.Chat photos](https://huggingface.co/datasets/DigiGreen/Crop_Disease_Images) (CC BY 4.0)
were sent in by farmers and reviewed by agronomists. 122 of them show chilli, or 118 without near-identical
copies. They are kept for checking only and must never be used for training. `field.py` shows what a trained
model says next to what the experts named.

- This is not an accuracy figure. The opinions come from photos, and experts named different causes for 5 of the
  118. In one of those, copies of a single photo were called virus and thrips.
- 36 of the 118 were called thrips or mites without virus. The model has no such class.
- The photos come mostly from Andhra Pradesh, Bihar and Telangana. None of the chilli photos is from Gujarat.
- `field-manifest.csv` leaves `observed_feature` empty until a reviewer has looked for visible curl.
  Pass the filled-in file with `--marks` to compare the model with those marks as well.

## Steps

```bash
pip install -r requirements.txt
python train.py --data /path/to/originals --model cnn
python train.py --data /path/to/originals --model dinov2
python evaluate.py --data /path/to/originals --run runs/cnn       # val: also sets the "unsure" cut-off
python evaluate.py --data /path/to/originals --run runs/cnn --part test   # once, for the chosen model
python field.py --data /path/to/Crop_Disease_Images --run runs/cnn        # field photos
python export.py --run runs/cnn --out ../data/model --version cnn-0.1
```

Then set `MODEL_DIR` for the server and the worker. Training downloads starting weights from Hugging Face.
If those downloads fail behind a proxy, set `HF_HUB_DISABLE_XET=1`.

`pytest` checks the split, the scores and the file format with random pictures and untrained networks.
The training loop has only been tried on made-up pictures, to see that every step runs.
