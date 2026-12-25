from io import BytesIO

from PIL import Image
from pypdf import PdfReader

from conftest import files, make_site, photo, start_visit


def test_company_and_logo(login, clean_state, tmp_path):
    client = login("a@example.com")
    r = client.post("/app/company", data={"name": "Sauber & Co"}, files={"logo": ("l.png", photo("PNG"), "image/png")})
    assert "Sauber &amp; Co" in r.text
    assert Image.open(BytesIO(client.get("/app/logo").content)).format == "PNG"
    r = client.post("/app/company", data={"name": "X"}, files={"logo": ("l.png", b"<svg/>", "image/png")})
    assert r.status_code == 400 and len(files(tmp_path)) == 1


def test_qr_pdf(login):
    client = login("a@example.com")
    site = make_site(client, "Kanzlei Şahin")
    r = client.get(f"/app/sites/{site.id}/qr.pdf")
    pages = PdfReader(BytesIO(r.content)).pages
    assert len(pages) == 1 and len(pages[0].images) == 1
    assert "Kanzlei Şahin" in pages[0].extract_text()


def test_renew_qr_invalidates_old_links(login):
    client = login("a@example.com")
    site = make_site(client)
    worker, visit_url = start_visit(site)
    client.post(f"/app/sites/{site.id}/renew-qr")
    assert worker.get(f"/q/{site.qr_token}").status_code == 404
    assert worker.get(visit_url).status_code == 404


def test_companies_cannot_see_each_other(login):
    a = login("a@example.com", "Firma A")
    client = a
    a.post("/app/company", data={"name": "Firma A"}, files={"logo": ("l.png", photo("PNG"), "image/png")})
    site = make_site(client, "Geheimes Objekt")
    b = login("b@example.com", "Firma B")

    assert "Geheimes Objekt" not in b.get("/app").text
    for path in (f"/app/sites/{site.id}", f"/app/sites/{site.id}/qr.pdf"):
        assert b.get(path).status_code == 404
    data = {"name": "Übernommen", "address": "x", "tasks": "x"}
    assert b.post(f"/app/sites/{site.id}", data=data).status_code == 404
    assert b.post(f"/app/sites/{site.id}/renew-qr").status_code == 404
    assert b.get("/app/logo").status_code == 404
    assert "Geheimes Objekt" in a.get("/app").text
    assert a.get(f"/q/{site.qr_token}").status_code == 200  # token unchanged
