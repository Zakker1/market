"""Application entry point: one modular monolith serving the API and the web pages.

Run from the backend folder:  .venv\\Scripts\\uvicorn app.main:app --reload
"""
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from .core import media, repo
from .core.config import settings
from .modules import auth, bot, catalog, listings, moderation, profile, search
from .web import routes as web


@asynccontextmanager
async def lifespan(_: FastAPI):
    # Tables are created by Alembic in production; create_all keeps a fresh dev checkout working.
    repo.init_db(with_demo=settings.seed_demo_data)
    if settings.media_backend == "s3":
        media.storage.ensure_bucket()
    yield


app = FastAPI(title=f"{settings.app_name} API", version="0.1.0", lifespan=lifespan,
              description="Маркетплейс объявлений с интеллектуальным поиском (каркас).")

if settings.environment == "development":
    # The Flutter app in a browser (flutter run -d chrome) runs on a random localhost port.
    app.add_middleware(CORSMiddleware, allow_origin_regex=r"http://(localhost|127\.0\.0\.1)(:\d+)?",
                       allow_methods=["*"], allow_headers=["*"])

for module in (auth, profile, catalog, listings, search, bot, moderation):
    app.include_router(module.router, prefix=settings.api_prefix)

app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")
if settings.media_backend == "local":
    Path(settings.media_dir).mkdir(parents=True, exist_ok=True)
    app.mount("/media", StaticFiles(directory=settings.media_dir), name="media")
app.include_router(web.router)


@app.get(f"{settings.api_prefix}/health", tags=["system"])
def health():
    return {"status": "ok", "environment": settings.environment}


@app.exception_handler(404)
async def not_found(request: Request, exc):
    if request.url.path.startswith(settings.api_prefix):
        return JSONResponse({"detail": getattr(exc, "detail", "Not found")}, status_code=404)
    response = web.render(request, "404.html")
    response.status_code = 404
    return response
