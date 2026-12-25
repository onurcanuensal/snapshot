from datetime import timedelta
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import images
from app.cleanup import cleanup
from app.db import Company, Visit, engine, now
from app.main import app
from conftest import files, make_site, photo, start_visit, upload


@pytest.fixture
def site(login):
    return make_site(login("a@example.com"))


def visit_row():
    with Session(engine) as db:
        visit = db.scalar(select(Visit))
        visit.photos  # load
        return visit


def age(**delta):
    with Session(engine) as db:
        db.scalar(select(Visit)).started_at = now() - timedelta(**delta)
        db.commit()


def test_full_visit(site, tmp_path):
    worker, url = start_visit(site)
    upload(worker, url, "before")
    upload(worker, url, "after")
    assert worker.post(f"{url}/save", data={"done": "1", "note": "Seife fehlt"}).status_code == 204
    page = worker.post(f"{url}/finish", data={"done": ["0", "1"], "note": "Seife fehlt"})
    assert "✅" in page.text
    visit = visit_row()
    assert [t["done"] for t in visit.tasks] == [True, True]
    assert visit.finished_at >= visit.started_at
    assert sorted(p.kind for p in visit.photos) == ["after", "before"]
    assert upload(worker, url).status_code == 409  # finished: read-only
    assert worker.get(f"{url}/photo/{visit.photos[0].id}").status_code == 409


def test_resume_from_same_phone_only(site):
    worker, url = start_visit(site)
    upload(worker, url)
    r = worker.get(f"/q/{site.qr_token}", follow_redirects=False)
    assert r.headers["location"] == url
    assert "photo/1" in worker.get(url).text
    assert TestClient(app).get(f"/q/{site.qr_token}", follow_redirects=False).status_code == 200


@pytest.mark.parametrize("fmt", ["JPEG", "PNG", "WEBP"])
def test_upload_types(site, fmt, tmp_path):
    worker, url = start_visit(site)
    upload(worker, url, data=photo(fmt))
    assert [Image.open(f).format for f in files(tmp_path)] == ["JPEG"]


@pytest.mark.parametrize("bad", [photo("GIF"), b"not an image", photo()[:100]])
def test_upload_rejects_wrong_content(site, bad, tmp_path):
    worker, url = start_visit(site)
    assert "kann nicht gelesen werden" in upload(worker, url, data=bad).text
    assert not files(tmp_path)


def test_upload_size_limit(site, tmp_path):
    worker, url = start_visit(site)
    assert "größer als 10 MB" in upload(worker, url, data=photo() + b"0" * images.MAX_BYTES).text
    assert upload(worker, url, data=b"0" * (images.MAX_BYTES + 2 * 1024 * 1024)).status_code == 413
    assert not files(tmp_path)


def test_gps_removed(site, tmp_path):
    exif = Image.Exif()
    exif[0x8825] = {1: "N", 2: (50.0, 56.0, 0.0)}
    original = photo(exif=exif)
    assert Image.open(BytesIO(original)).getexif().get_ifd(0x8825)
    worker, url = start_visit(site)
    upload(worker, url, data=original)
    assert not Image.open(files(tmp_path)[0]).getexif()


def test_delete_photo(site, tmp_path):
    worker, url = start_visit(site)
    upload(worker, url)
    worker.post(f"{url}/photo/1/delete")
    assert not files(tmp_path) and not visit_row().photos


def test_photo_is_bound_to_its_visit(site):
    worker, url = start_visit(site)
    upload(worker, url)
    other, other_url = start_visit(site, "Ana")
    assert other.get(f"{other_url}/photo/1").status_code == 404
    assert other.post(f"{other_url}/photo/1/delete").status_code == 404
    assert worker.get(f"{url}/photo/1").status_code == 200


def test_visit_of_another_site_is_not_reachable(login, site):
    foreign = make_site(login("b@example.com"), "Fremd")
    worker, url = start_visit(site)
    visit_token = url.rsplit("/", 1)[1]
    assert worker.get(f"/q/{foreign.qr_token}/{visit_token}").status_code == 404


def test_expired_visit_is_closed(site):
    worker, url = start_visit(site)
    age(hours=25)
    assert "⌛" in worker.get(url).text
    assert upload(worker, url).status_code == 409


@pytest.mark.parametrize("lang,word", [("de", "Einsatz starten"), ("en", "Start job"), ("tr", "İşe başla"),
                                       ("pl", "Rozpocznij pracę"), ("ro", "Începe lucrarea")])
def test_languages(site, lang, word):
    worker = TestClient(app)
    assert word in worker.get(f"/q/{site.qr_token}?lang={lang}").text
    assert word in worker.get(f"/q/{site.qr_token}").text  # remembered


@pytest.mark.parametrize("plan,days", [("free", 30), ("pro", 365)])
def test_retention(site, plan, days, tmp_path):
    worker, url = start_visit(site)
    upload(worker, url)
    with Session(engine) as db:
        db.scalar(select(Company)).plan = plan
        db.commit()
    age(days=days - 1)
    cleanup()
    assert files(tmp_path)
    age(days=days + 1)
    cleanup()
    assert not files(tmp_path)
    with Session(engine) as db:
        assert db.scalar(select(Visit)) is None
