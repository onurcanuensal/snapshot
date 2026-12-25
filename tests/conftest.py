import logging
import os
import re
from io import BytesIO

# Always a separate database: the tests empty every table.
url = os.getenv("DATABASE_URL", "postgresql+psycopg://doneshot:doneshot@localhost:5433/doneshot_test")
if not url.endswith("_test"):
    url += "_test"
os.environ["DATABASE_URL"] = url
os.environ["SMTP_HOST"] = ""
os.environ["BASE_URL"] = "http://testserver"

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app import config, security
from app.db import Base, Site, engine
from app.main import app


@pytest.fixture(scope="session", autouse=True)
def database():
    server, name = url.rsplit("/", 1)
    admin = create_engine(f"{server}/postgres", isolation_level="AUTOCOMMIT")
    with admin.connect() as db:
        if not db.scalar(text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": name}):
            db.execute(text(f'CREATE DATABASE "{name}"'))
    command.upgrade(Config("alembic.ini"), "head")


@pytest.fixture(autouse=True)
def clean_state(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    security._hits.clear()
    with engine.begin() as db:
        tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
        db.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))


def photo(fmt="JPEG", size=(400, 300), **kw):
    out = BytesIO()
    Image.new("RGB", size, "green").save(out, fmt, **kw)
    return out.getvalue()


def files(data_dir):
    return [p for p in data_dir.rglob("*") if p.is_file()]


@pytest.fixture
def login(caplog):
    """Sign in through the real e-mail link; returns a client with its own cookies."""
    def _login(email, company="Glanz GmbH"):
        client = TestClient(app)
        caplog.set_level(logging.INFO, logger="doneshot")
        caplog.clear()
        client.post("/login", data={"email": email})
        token = re.search(r"token=([\w-]+)", caplog.text)[1]
        client.post("/login/verify", data={"token": token})
        if company:
            client.post("/app/company", data={"name": company})
        return client
    return _login


def make_site(client, name="Büro Müller", tasks="Boden wischen\nMüll leeren"):
    r = client.post("/app/sites/new", data={"name": name, "address": "Hauptstr. 1, Köln", "tasks": tasks},
                    follow_redirects=False)
    site_id = int(re.search(r"/app/sites/(\d+)", r.headers["location"])[1])
    with Session(engine) as db:
        return db.get(Site, site_id)


def start_visit(site, name="Łukasz"):
    worker = TestClient(app)
    r = worker.post(f"/q/{site.qr_token}", data={"name": name}, follow_redirects=False)
    return worker, r.headers["location"]


def upload(worker, visit_url, kind="before", data=None):
    return worker.post(f"{visit_url}/photo/{kind}", files={"photo": ("a.jpg", data or photo(), "image/jpeg")})
