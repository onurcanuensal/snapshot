import os
import sqlite3
import time
from contextlib import closing
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from pypdf import PdfReader

import main

client = TestClient(main.app)


@pytest.fixture(autouse=True)
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "DATA", tmp_path)
    return tmp_path


def photo(fmt="JPEG", size=(400, 300), **kw):
    out = BytesIO()
    Image.new("RGB", size, "green").save(out, fmt, **kw)
    return out.getvalue()


def post(before=None, after=None, **fields):
    data = {"company": "Yılmaz & Şahin GmbH", "place": "Köln", "work": "Bad gefliest", **fields}
    return client.post("/report", data=data, files={
        "before": ("a.jpg", before or photo(), "image/jpeg"),
        "after": ("b.jpg", after or photo(), "image/jpeg"),
    })


def counts(path):
    with closing(sqlite3.connect(path / "counts.db")) as db:
        return dict(db.execute("SELECT * FROM counts"))


def stored(path):
    return list((path / "files").glob("*/*"))


@pytest.mark.parametrize("fmt", ["JPEG", "PNG", "WEBP"])
def test_upload_allowed_types(fmt, data_dir):
    assert post(before=photo(fmt)).status_code == 200
    assert len(stored(data_dir)) == 3
    assert counts(data_dir) == {"reports": 1}


@pytest.mark.parametrize("bad", [photo("GIF"), b"not an image", photo()[:100]])
def test_upload_rejects_wrong_content(bad, data_dir):
    r = post(before=bad)
    assert r.status_code == 400 and "kein gültiges" in r.text
    assert not stored(data_dir)


def test_upload_rejects_too_big(data_dir):
    r = post(before=photo() + b"0" * main.MAX_BYTES)
    assert r.status_code == 400 and "10 MB" in r.text
    assert post(before=b"0" * main.MAX_BODY).status_code == 413
    assert not stored(data_dir)


def test_upload_rejects_missing_text(data_dir):
    assert post(company="   ").status_code == 400
    assert not stored(data_dir)


def test_gps_removed(data_dir):
    exif = Image.Exif()
    exif[0x8825] = {1: "N", 2: (50.0, 56.0, 0.0)}
    original = photo(exif=exif)
    assert Image.open(BytesIO(original)).getexif().get_ifd(0x8825)
    r = post(before=original)
    for f in stored(data_dir):
        if f.suffix == ".jpg":
            assert not Image.open(f).getexif()
    for page_image in PdfReader(BytesIO(r.content)).pages[0].images:
        assert not Image.open(BytesIO(page_image.data)).getexif()


@pytest.mark.parametrize("lang,title", [("de", "Arbeitsbericht"), ("en", "Work report")])
def test_pdf(lang, title):
    r = post(lang=lang)
    assert r.headers["content-type"] == "application/pdf"
    reader = PdfReader(BytesIO(r.content))
    assert len(reader.pages) == 1
    text = reader.pages[0].extract_text()
    for part in (title, "Yılmaz & Şahin GmbH", "Köln", "Bad gefliest", "[NAME]"):
        assert part in text
    assert len(reader.pages[0].images) >= 1


def test_pdf_long_text_stays_on_one_page():
    r = post(company="W" * 80, place="W" * 80, work="Wand gestrichen. " * 88,
             before=photo(size=(300, 900)))
    assert r.status_code == 200
    assert len(PdfReader(BytesIO(r.content)).pages) == 1
    r = post(work="a\n" * 700)
    assert r.status_code == 400 and "zu lang" in r.text


def test_deletion_after_24h(data_dir):
    post()
    post()
    old, new = (data_dir / "files").iterdir()
    then = time.time() - main.TTL
    os.utime(old, (then, then))
    main.cleanup()
    assert not old.exists() and new.exists()
    assert counts(data_dir) == {"reports": 2}


def test_cleanup_runs_on_startup(data_dir):
    post()
    folder = next((data_dir / "files").iterdir())
    os.utime(folder, (0, 0))
    with TestClient(main.app) as c:
        c.get("/")
    assert not folder.exists()


def test_pro_click_counted(data_dir):
    r = client.post("/pro", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == main.STRIPE_LINK
    assert counts(data_dir) == {"pro_clicks": 1}


def test_pages():
    assert "Firmenname" in client.get("/").text
    assert "Company name" in client.get("/?lang=en").text
