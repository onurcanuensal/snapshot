import logging
import re

from fastapi.testclient import TestClient

from app.main import app


def test_login_link_works_once(caplog):
    caplog.set_level(logging.INFO, logger="doneshot")
    client = TestClient(app)
    client.post("/login", data={"email": "Chef@Example.com"})
    token = re.search(r"token=([\w-]+)", caplog.text)[1]
    client.get(f"/login/verify?token={token}")  # a mail scanner: must not use up the link
    r = client.post("/login/verify", data={"token": token}, follow_redirects=False)
    assert r.status_code == 303 and "httponly" in r.headers["set-cookie"].lower()
    assert client.post("/login/verify", data={"token": token}).status_code == 400


def test_app_needs_login():
    r = TestClient(app).get("/app", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/login"


def test_logout(login):
    client = login("a@example.com")
    session = client.cookies["session"]
    client.post("/logout")
    client.cookies.set("session", session)
    assert client.get("/app", follow_redirects=False).status_code == 303


def test_login_rate_limit():
    client = TestClient(app)
    codes = [client.post("/login", data={"email": "a@example.com"}).status_code for _ in range(6)]
    assert codes == [200] * 5 + [429]


def test_foreign_origin_rejected():
    r = TestClient(app).post("/login", data={"email": "a@example.com"}, headers={"origin": "https://evil.example"})
    assert r.status_code == 403
