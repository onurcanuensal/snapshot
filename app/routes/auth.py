import re
from datetime import timedelta

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app import config, mail
from app.db import Company, LoginSession, LoginToken, get_db, now
from app.security import allow, digest, new_token
from app.web import client_ip, render, set_private_cookie

router = APIRouter()
SESSION_DAYS = 30


def current_company(request: Request, db: Session = Depends(get_db)):
    token = request.cookies.get("session", "")
    company = db.scalar(
        select(Company).join(LoginSession, LoginSession.company_id == Company.id)
        .where(LoginSession.token_hash == digest(token), LoginSession.expires_at > now())
    )
    if not company:
        raise HTTPException(401)
    return company


@router.get("/login")
def login_form(request: Request):
    return render(request, "login.html")


@router.post("/login")
def login(request: Request, email: str = Form(""), db: Session = Depends(get_db)):
    email = email.strip().lower()
    if len(email) > 254 or not re.fullmatch(r"[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]+", email):
        return render(request, "login.html", status=400, error="bad_email")
    if not (allow(f"login-ip:{client_ip(request)}", 10, 900) and allow(f"login:{email}", 5, 900)):
        return render(request, "login.html", status=429, error="rate")
    token = new_token()
    db.add(LoginToken(token_hash=digest(token), email=email, expires_at=now() + timedelta(minutes=15)))
    db.commit()
    page = render(request, "message.html", key="sent")
    mail.send_login_link(email, f"{config.BASE_URL}/login/verify?token={token}",
                         page.context["t"]["mail_subject"], page.context["t"]["mail_text"])
    return page


# A button instead of logging in on GET: mail scanners open links and would use up the token.
@router.get("/login/verify")
def verify_form(request: Request, token: str = ""):
    return render(request, "verify.html", token=token)


@router.post("/login/verify")
def verify(request: Request, token: str = Form(""), db: Session = Depends(get_db)):
    email = db.scalar(  # delete and read in one step: the link works once
        delete(LoginToken).where(LoginToken.token_hash == digest(token), LoginToken.expires_at > now())
        .returning(LoginToken.email)
    )
    if not email:
        return render(request, "message.html", status=400, key="bad_link")
    db.execute(insert(Company).values(email=email).on_conflict_do_nothing())
    company = db.scalar(select(Company).where(Company.email == email))
    session = new_token()
    db.add(LoginSession(token_hash=digest(session), company_id=company.id,
                        expires_at=now() + timedelta(days=SESSION_DAYS)))
    db.commit()
    response = RedirectResponse("/app", 303)
    set_private_cookie(response, "session", session, SESSION_DAYS * 86400)
    return response


@router.post("/logout")
def logout(request: Request, db: Session = Depends(get_db)):
    db.execute(delete(LoginSession).where(LoginSession.token_hash == digest(request.cookies.get("session", ""))))
    db.commit()
    response = RedirectResponse("/login", 303)
    response.delete_cookie("session")
    return response
