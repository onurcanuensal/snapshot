import asyncio
import os
import shutil
import sqlite3
import time
import uuid
from contextlib import asynccontextmanager, closing
from datetime import datetime
from io import BytesIO
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.responses import PlainTextResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from fpdf import FPDF
from PIL import Image, ImageOps

BASE = Path(__file__).parent
DATA = Path(os.getenv("DATA_DIR", BASE / "data"))
APP_NAME = os.getenv("APP_NAME", "[NAME]")
STRIPE_LINK = os.getenv("STRIPE_LINK", "https://buy.stripe.com/PLATZHALTER")

MAX_BYTES = 10 * 1024 * 1024
MAX_BODY = 2 * MAX_BYTES + 1024 * 1024
MAX_PIXELS = 60_000_000
MAX_NAME, MAX_WORK = 80, 1500
TTL = 24 * 3600
CLEANUP_EVERY = 600

TEXT = {
    "de": {
        "heading": "Arbeitsbericht erstellen", "title": "Arbeitsbericht",
        "before": "Vorher-Foto", "after": "Nachher-Foto", "company": "Firmenname",
        "place": "Ort", "work": "Erledigte Arbeiten", "date": "Erstellt am",
        "submit": "PDF-Bericht herunterladen", "pro": "Ohne unser Logo: 19 €/Monat",
        "hint": "JPG, PNG oder WebP, max. 10 MB. Fotos und PDF werden nach 24 Stunden gelöscht.",
        "footer": "Erstellt mit", "other": "English", "filename": "arbeitsbericht.pdf",
        "missing": "Bitte alle Felder ausfüllen.",
        "too_long": "Der Text ist zu lang für eine Seite. Bitte kürzen.",
        "too_big": "Ein Foto ist größer als 10 MB.",
        "bad_image": "Ein Foto ist kein gültiges JPG-, PNG- oder WebP-Bild (oder hat zu viele Pixel).",
    },
    "en": {
        "heading": "Create a work report", "title": "Work report",
        "before": "Before photo", "after": "After photo", "company": "Company name",
        "place": "Location", "work": "Work completed", "date": "Created on",
        "submit": "Download PDF report", "pro": "Without our logo: €19/month",
        "hint": "JPG, PNG or WebP, max. 10 MB. Photos and PDF are deleted after 24 hours.",
        "footer": "Created with", "other": "Deutsch", "filename": "work-report.pdf",
        "missing": "Please fill in all fields.",
        "too_long": "The text is too long for one page. Please shorten it.",
        "too_big": "A photo is larger than 10 MB.",
        "bad_image": "A photo is not a valid JPG, PNG or WebP image (or has too many pixels).",
    },
}


def count(name):
    DATA.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(DATA / "counts.db")) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS counts (name TEXT PRIMARY KEY, n INTEGER NOT NULL)")
        db.execute("INSERT INTO counts VALUES (?, 1) ON CONFLICT(name) DO UPDATE SET n = n + 1", (name,))


def cleanup():
    # One interval early, so nothing survives past 24 h.
    cutoff = time.time() - (TTL - CLEANUP_EVERY)
    for folder in (DATA / "files").glob("*"):
        if folder.stat().st_mtime <= cutoff:
            shutil.rmtree(folder, ignore_errors=True)


async def cleanup_loop():
    while True:
        try:
            cleanup()
        except OSError as e:  # must not end the loop
            print(f"cleanup failed: {e}")
        await asyncio.sleep(CLEANUP_EVERY)


@asynccontextmanager
async def lifespan(app):
    task = asyncio.create_task(cleanup_loop())
    yield
    task.cancel()


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
templates = Jinja2Templates(directory=BASE / "templates")


@app.middleware("http")
async def limit_body(request: Request, call_next):
    # Refuse oversized uploads before they are spooled to disk.
    if request.method == "POST" and request.url.path == "/report":
        length = request.headers.get("content-length", "")
        if not length.isdigit() or int(length) > MAX_BODY:
            return PlainTextResponse("Upload too large / Upload zu groß (max. 10 MB)", 413)
    return await call_next(request)


def page(request, lang, error=None, values=None):
    return templates.TemplateResponse(
        request, "index.html",
        {"lang": lang, "t": TEXT[lang], "error": error and TEXT[lang][error],
         "v": values or {}, "max_name": MAX_NAME, "max_work": MAX_WORK},
        status_code=400 if error else 200,
    )


def clean_photo(upload):
    """Return the upload as a fresh, upright JPEG without any metadata (incl. GPS)."""
    raw = upload.file.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("too_big")
    try:
        img = Image.open(BytesIO(raw), formats=["JPEG", "PNG", "WEBP"])
        if img.width * img.height > MAX_PIXELS:
            raise ValueError("too many pixels")
        img.draft("RGB", (1600, 1600))
        img = ImageOps.exif_transpose(img).convert("RGBA")
        img.thumbnail((1600, 1600))
    except Exception as e:  # Pillow raises many types on broken files
        raise ValueError("bad_image") from e
    clean = Image.new("RGB", img.size, "white")  # new image: carries no metadata
    clean.paste(img, mask=img.getchannel("A"))
    out = BytesIO()
    clean.save(out, "JPEG", quality=85)
    return out.getvalue()


def build_pdf(lang, company, place, work, before, after, now):
    t = TEXT[lang]
    pdf = FPDF(format="A4")
    pdf.set_auto_page_break(False)
    pdf.add_font("dejavu", "", BASE / "fonts" / "DejaVuSans.ttf")
    pdf.add_page()

    def block(text, size, gap=2):
        pdf.set_font("dejavu", size=size)
        pdf.set_x(pdf.l_margin)
        pdf.multi_cell(pdf.epw, size * 0.5, text, align="L", new_x="LMARGIN", new_y="NEXT")
        pdf.ln(gap)

    block(t["title"], 20)
    block(f"{t['date']}: {now:%d.%m.%Y %H:%M}", 9, 4)
    block(f"{t['company']}: {company}", 12)
    block(f"{t['place']}: {place}", 12, 4)
    block(t["work"], 13)

    # Shrink the work text until at least 90 mm remain for the photos.
    for size in (11, 10, 9, 8):
        pdf.set_font("dejavu", size=size)
        height = pdf.multi_cell(pdf.epw, size * 0.5, work, align="L", dry_run=True, output="HEIGHT")
        if pdf.get_y() + height <= 180:
            break
    else:
        raise ValueError("too_long")
    block(work, size, 4)

    top, width = pdf.get_y(), (pdf.epw - 6) / 2
    for i, (label, photo) in enumerate(((t["before"], before), (t["after"], after))):
        x = pdf.l_margin + i * (width + 6)
        pdf.set_font("dejavu", size=11)
        pdf.set_xy(x, top)
        pdf.cell(width, 6, label)
        w, h = Image.open(BytesIO(photo)).size
        scale = min(width / w, (278 - top - 8) / h)
        pdf.image(BytesIO(photo), x=x, y=top + 8, w=w * scale, h=h * scale)

    pdf.set_font("dejavu", size=8)
    pdf.set_xy(pdf.l_margin, 283)
    pdf.cell(pdf.epw, 5, f"{t['footer']} {APP_NAME}", align="C")
    return bytes(pdf.output())


@app.get("/")
def index(request: Request, lang: str = "de"):
    return page(request, lang if lang in TEXT else "de")


@app.post("/report")
def report(
    request: Request,
    before: UploadFile = File(...),
    after: UploadFile = File(...),
    company: str = Form(""),
    place: str = Form(""),
    work: str = Form(""),
    lang: str = Form("de"),
):
    lang = lang if lang in TEXT else "de"
    values = {
        "company": company.strip(),
        "place": place.strip(),
        "work": work.replace("\r\n", "\n").strip(),
    }
    try:
        if not all(values.values()):
            raise ValueError("missing")
        if (len(values["company"]) > MAX_NAME or len(values["place"]) > MAX_NAME
                or len(values["work"]) > MAX_WORK):
            raise ValueError("too_long")
        photos = clean_photo(before), clean_photo(after)
        pdf = build_pdf(lang, **values, before=photos[0], after=photos[1],
                        now=datetime.now(ZoneInfo("Europe/Berlin")))
    except ValueError as e:
        if str(e) not in TEXT[lang]:
            raise
        return page(request, lang, str(e), values)

    folder = DATA / "files" / uuid.uuid4().hex
    folder.mkdir(parents=True)
    (folder / "before.jpg").write_bytes(photos[0])
    (folder / "after.jpg").write_bytes(photos[1])
    (folder / "report.pdf").write_bytes(pdf)
    count("reports")
    return Response(pdf, media_type="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="{TEXT[lang]["filename"]}"',
        "Cache-Control": "no-store",
    })


@app.post("/pro")
def pro():
    count("pro_clicks")
    return RedirectResponse(STRIPE_LINK, status_code=303)
