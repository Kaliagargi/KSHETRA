# KSHETRA
Every field, understood.

**A second look at chilli leaf curl.** A grower in Gujarat takes three photos and answers a few questions.
The app shows what is missing, suggests one next step and sends the case to a specialist. The specialist
gives an opinion before seeing anything the software suggested.

This is a pilot build for a student project. It has not been tested with growers. There is no trained image
model, no confirmed specialist and no accuracy figure for Gujarat. The app never names a cause or a
treatment by itself.

## Try it

You need [Docker](https://docs.docker.com/get-docker/).

```bash
cp .env.example .env        # then set DB_PASSWORD
docker compose up --build
```

Open <http://localhost:8000>. In a second terminal, make accounts for the review side at
<http://localhost:8000/#/staff>. Use a private window, so the grower's reports stay in the first one.

```bash
docker compose exec api python -m app.manage add-staff --role reviewer --login demo --speciality practice --practice
docker compose exec api python -m app.manage add-staff --role curator --login curator
```

Practice reports go only to `--practice` reviewers. Real reports go only to the others.

A phone needs an `https://` address before it will allow the camera, the microphone or offline use.
See [docs/running.md](docs/running.md).

## What is here

| Folder | What it does |
| --- | --- |
| `frontend/` | Web app for growers (Gujarati, Hindi, English), and the specialist and curator screens |
| `backend/` | API, database, background worker, rules, exports |
| `ml/` | Code for the image baseline. **Nothing has been trained** |
| `docs/` | [Running it](docs/running.md) and [how it decides, and what is still open](docs/design.md) |

## Sources and licences

Weather: [Open-Meteo](https://open-meteo.com/) (CC BY 4.0; the free service is for non-commercial use).
Satellite: contains modified Copernicus Sentinel data, read from the
[Sentinel-2 COG archive](https://registry.opendata.aws/sentinel-2-l2a-cogs/).
Map: [OpenFreeMap](https://openfreemap.org/), © OpenMapTiles, data from OpenStreetMap.
