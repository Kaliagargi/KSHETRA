from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import text

from .config import settings
from .db import SessionLocal
from .routes import account, cases, staff

app = FastAPI(title="Kshetra", docs_url="/api/docs", openapi_url="/api/openapi.json")
for r in (account.router, cases.router, staff.router):
    app.include_router(r, prefix="/api")

CSP = ("default-src 'self'; img-src 'self' blob: data: https://tiles.openfreemap.org; media-src 'self' blob:; "
       "connect-src 'self' https://tiles.openfreemap.org; worker-src 'self' blob:; style-src 'self' 'unsafe-inline'; "
       "font-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")


@app.middleware("http")
async def headers(request: Request, call_next):
    response = await call_next(request)
    if not request.url.path.startswith("/api/docs"):
        response.headers["Content-Security-Policy"] = CSP
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(self), microphone=(self), geolocation=(self)"
    if request.url.path.startswith("/api/") and "Cache-Control" not in response.headers:
        response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/api/health")
def health():
    with SessionLocal() as db:
        db.execute(text("SELECT 1"))
    return {"ok": True}


@app.get("/api/{path:path}", include_in_schema=False)
def unknown_api(path: str):
    return JSONResponse({"detail": {"code": "not_found"}}, 404)


if settings.frontend_dist:
    dist = Path(settings.frontend_dist).resolve()

    @app.get("/{path:path}", include_in_schema=False)
    def website(path: str):
        file = (dist / path).resolve()
        if path and file.is_file() and file.is_relative_to(dist):
            # Built files carry a hash in their name. Everything else must be checked again each time.
            cache = "public, max-age=31536000, immutable" if path.startswith("assets/") else "no-cache"
            return FileResponse(file, headers={"Cache-Control": cache})
        return FileResponse(dist / "index.html", headers={"Cache-Control": "no-cache"})
