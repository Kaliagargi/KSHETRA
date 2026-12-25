# KSHETRA

Every field, understood.

Kshetra shows a farmer which parts of a field are probably dry, how deep, how urgent it is and
when to irrigate. It uses weather and satellite data, with no sensor in the field. It is a student
research project for a small pilot: 10 to 12 farmers and one research centre.

**Read this first.** The model in `models/v0.1` is experimental. It learned from weather stations
in the United States and has never been checked against a soil reading in India. Do not decide
irrigation from it alone. [What it gets right and wrong](models/v0.1/MODEL_CARD.md).

## Try it on a laptop

Install [Docker Desktop](https://www.docker.com/products/docker-desktop/), then:

```
git clone -b pipeline https://github.com/Kaliagargi/KSHETRA.git
cd KSHETRA
docker compose up --build
```

Open http://localhost:3000. The usernames and passwords are printed by
`docker compose logs prepare`. More in [docs/run-locally.md](docs/run-locally.md).

## What is where

| Folder | What it holds |
|---|---|
| `soil_model/` | Soil calculations and advice rules, shared by training and the app |
| `training/` | Cleaning, training and testing the model |
| `models/` | Released models, each with its model card |
| `backend/` | FastAPI service, prediction worker and database changes |
| `web/` | Next.js website in English and Hindi |
| `infra/` | AWS setup in Terraform, and the release script |
| `docs/` | Guides and the API description |

A request goes: website → API → job in the database → worker, which reads weather and satellite
data, runs the model and saves the result → website.

Inside `backend/src/kshetra/`, `domain/` holds the rules, `services/` what users can do,
`adapters/` everything that talks to the outside (database, AWS, weather, satellite, search) and
`bootstrap.py` picks the adapters. An automatic check stops code that breaks these layers.

## Rules the app keeps

- Missing weather gives "Not sure", never a made-up number.
- A crop's values come from web pages with links, and a person must approve them before the app
  gives irrigation advice for that crop.
- Each farmer sees only their own fields. The database enforces this too.
- Phone numbers are encrypted. Names, numbers and positions are kept out of the logs.

## For developers

You need [uv](https://docs.astral.sh/uv/), Node.js 22, and PostgreSQL 16 with PostGIS for the
backend tests (or set `TEST_DATABASE_URL` to an empty one).

```
uv sync
uv run pytest
uv run ruff check . && uv run mypy soil_model/src training/src backend/src && uv run lint-imports
cd web && npm ci && npm run lint && npm run build && npm test
```

After changing the API, run `uv run python -m kshetra.manage write-openapi docs/openapi.json` and
then `npm run types` in `web/`.

Going online: [docs/deploy.md](docs/deploy.md). Training: [docs/training.md](docs/training.md).
