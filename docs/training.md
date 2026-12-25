# Training a model

No command here downloads or trains anything unless it is given `--approved`, and it should get
that only after the project owner says so. Without it, the command explains itself and stops.

| Step | Command |
|---|---|
| See what a download would fetch | `uv run training plan noaa_crn` |
| Download one source | `uv run training fetch noaa_crn --approved` |
| Make the training table | `uv run training table --config training/configs/<file>.yaml --approved` |
| Tune, test and fit | `uv run training fit --config training/configs/<file>.yaml --approved` |
| Compare with the release gates | `uv run training gates <run>` |

The readers that exist are NOAA CRN soil stations, NASA POWER weather, and the centre's own
samples. Readers for Sentinel images and soil maps are not written yet; they need approval for
those downloads first.

Test years and test places are never used for training, so the scores are honest. The gates in
`training/gates.yaml` include a test on Indian soil samples, so no model can pass them before the
research centre has taken some. A model that has not passed cannot be signed, and an unsigned model
runs online only if a person allows it by name.

`models/v0.1` came from an earlier experiment and was only repacked here. No training has been run
with this code on real data.
