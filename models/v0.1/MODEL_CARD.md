# Kshetra soil dryness model v0.1

Status: experimental. **Not checked against any soil reading in India or in an irrigated field.**

- Predicts relative wetness (0 = as dry as that soil normally gets, 100 = as wet) at 5, 10, 20,
  50 and 100 cm.
- Trained on 115 US climate stations (NOAA) and NASA POWER weather, 2011 to 2025.
- Tested on sites and years it had not seen (2022 to 2025).

| Depth | Error, all sites | Error, warm sites | "Dry" is right, all | Dry days caught |
|---|---|---|---|---|
| 5 cm | 14 | 16 | 79% | 69% |
| 10 cm | 15 | 17 | 77% | not reported |
| 20 cm | 18 | 20 | 76% | 49% |
| 50 cm | 22 | 23 | 75% | 23% |
| 100 cm | 23 | 25 | 67% | not reported |

Error is in points on the 0 to 100 scale.

Known problems:

- It misses many dry days at 20 cm and deeper.
- At warm sites it is no better than a plain water balance from 20 cm down.
- The blend with the water balance was chosen after seeing the test scores, so those scores are
  slightly optimistic.
- It does not meet the release gates in `training/gates.yaml`, so it is not signed.
- The live app uses Open-Meteo weather, while training used NASA weather. The two have not been
  compared yet.
