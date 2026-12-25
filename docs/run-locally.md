# Run Kshetra on a laptop

This works the same on Windows, Mac and Linux. It needs no online account, and it costs nothing.

1. Install [Docker Desktop](https://www.docker.com/products/docker-desktop/) and start it.
2. Open a terminal (on Windows: PowerShell) and run:

   ```
   git clone -b pipeline https://github.com/Kaliagargi/KSHETRA.git
   cd KSHETRA
   docker compose up --build
   ```

   The first time takes several minutes, because it downloads and builds everything.
3. In a second terminal, in the same folder, read the passwords:

   ```
   docker compose logs prepare
   ```

4. Open http://localhost:3000 and log in.

| Username | Who it is |
|---|---|
| `farmer_demo` | A farmer: draws fields and sees results |
| `centre_demo` | A researcher at the Kshetra Demo Research Centre: fills in crops, adds soil samples, sees fields a farmer has shared |
| `kshetra_admin` | Makes logins and approves crops |

## A full tour

1. As the farmer, add a field: tap its corners on the map, name it, type the crop.
2. The first result appears after a short wait. It has no irrigation advice yet, because nobody
   has approved the crop's values.
3. As the centre, open Crops and fill in the missing values. As the admin, approve the crop.
4. As the farmer, add the sowing date. The advice now appears, with its reasons.
5. In the farmer's field, share it with the centre. As the centre, add a soil sample and compare.

## Without internet, or without waiting

Copy `.env.example` to `.env` and set `USE_TEST_WEATHER=true`. The weather and satellite images are
then invented, and every result says so. Never show these results as real ones.

## Better results

Put these in `.env`, then run `docker compose up` again. Never commit that file.

- `LANGSEARCH_API_KEY`: the app then searches the web for a new crop's details.
- `COPERNICUS_CLIENT_ID` and `COPERNICUS_CLIENT_SECRET`: the app then reads satellite images and
  shows patches inside a field. Without them there is one result for the whole field.

## If something is wrong

| What you see | What to do |
|---|---|
| "port is already allocated" | Another program uses port 3000. Close it and start again. |
| The page does not open | Wait until `docker compose ps` shows `api` and `web` running. |
| A field stays on "waiting" | Read `docker compose logs worker`. |
| You want to start fresh | `docker compose down -v` deletes all fields and logins on this laptop. |
