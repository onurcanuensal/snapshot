import asyncio
import logging
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.responses import PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException

from app import config, images
from app.cleanup import cleanup
from app.routes import auth, boss, worker
from app.web import render

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
log = logging.getLogger("doneshot")
MAX_BODY = images.MAX_BYTES + 1024 * 1024  # one image per request


async def cleanup_loop():
    while True:
        try:
            await asyncio.to_thread(cleanup)
        except Exception:  # must not end the loop
            log.exception("cleanup failed")
        await asyncio.sleep(3600)


@asynccontextmanager
async def lifespan(app):
    task = asyncio.create_task(cleanup_loop())
    yield
    task.cancel()


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
# check_dir=False: app.css is only built inside Docker.
app.mount("/static", StaticFiles(directory=config.APP_DIR / "static", check_dir=False), name="static")
for module in (auth, boss, worker):
    app.include_router(module.router)


@app.middleware("http")
async def guard(request: Request, call_next):
    if request.method == "POST":
        origin = request.headers.get("origin")
        if origin and urlsplit(origin).netloc != request.headers.get("host"):
            return PlainTextResponse("Forbidden", 403)
        length = request.headers.get("content-length", "")
        if not length.isdigit() or int(length) > MAX_BODY:  # before anything is spooled to disk
            return PlainTextResponse("Upload too large / Upload zu groß (max. 10 MB)", 413)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "same-origin"  # URLs contain secret tokens
    response.headers["Content-Security-Policy"] = "default-src 'self'; frame-ancestors 'none'"
    if not request.url.path.startswith("/static/"):
        response.headers.setdefault("Cache-Control", "no-store")
    return response


@app.exception_handler(HTTPException)
async def http_error(request: Request, exc: HTTPException):
    if exc.status_code == 401:
        return RedirectResponse("/login", 303)
    if exc.status_code == 404:
        return render(request, "message.html", request.url.path.startswith("/q/"), 404, key="not_found")
    return PlainTextResponse(str(exc.detail), exc.status_code)


@app.get("/")
def home():
    return RedirectResponse("/app")  # the company website arrives in phase 3
