# Running the app

## Without Docker

You need Python 3.13, Node 22 and PostgreSQL 16 with PostGIS.

```bash
cd backend
pip install -r requirements-dev.txt
export DATABASE_URL=postgresql+psycopg://kshetra:kshetra@localhost:5432/kshetra
alembic upgrade head
python -m app.manage load-sources
uvicorn app.main:app --reload      # terminal 1
python -m app.worker               # terminal 2

cd ../frontend && npm install && npm run dev   # terminal 3, http://localhost:5173
```

Without the worker, reports still arrive, but photos stay hidden from specialists because nobody has checked them.

## Tests

```bash
cd backend && python -m pytest                          # empties the database kshetra_test
cd frontend && npm run build && npm test && npm run e2e # the browser tests use kshetra_test as well
cd ml && python -m pytest                               # needs ml/requirements.txt
```

Do not run the server tests and the browser tests at the same time. They share one database.

## Putting it online

- Put a web server with HTTPS in front of port 8000. Without HTTPS, phones block the camera and offline use.
- The sign-in limits count tries for each address. Behind a web server, start the API with
  `--proxy-headers --forwarded-allow-ips=<address of that server>`. Otherwise everybody shares one limit.
- Set your own `DB_PASSWORD`. Back up the database and the media volume together.
- `STORAGE=s3` needs a private bucket and AWS credentials in the environment. It has not been tested against
  a real bucket.

## Everyday work for the curator

1. **Cases:** decide on photos the check held back (not a plant, or possibly a face). Add a second reviewer
   when two views are needed. Tick the four checks before a case can be exported.
2. **Follow-ups:** the app sends no messages. This page lists who to call, with the phone number if one was given.
3. **Withdrawals:** a withdrawn case disappears from reviewers and new exports at once. Deleting its files is a
   separate step on this page, and it is permanent. Copies already downloaded have to be deleted by hand.
4. **Sources:** read each passage at its link before approving it for reviewers.
