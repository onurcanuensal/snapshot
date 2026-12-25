from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, RedirectResponse, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import config, images, pdf
from app.db import Company, Site, get_db
from app.routes.auth import current_company
from app.security import new_token
from app.web import render

router = APIRouter(prefix="/app")
MAX_TASKS, MAX_TASK = 50, 120


def own_site(site_id: int, company: Company = Depends(current_company), db: Session = Depends(get_db)):
    """The only way chef routes load a site: another company's site does not exist."""
    site = db.scalar(select(Site).where(Site.id == site_id, Site.company_id == company.id))
    if not site:
        raise HTTPException(404)
    return site


@router.get("")
def index(request: Request, company: Company = Depends(current_company), db: Session = Depends(get_db)):
    if not company.name:
        return RedirectResponse("/app/company", 303)
    sites = db.scalars(select(Site).where(Site.company_id == company.id).order_by(Site.name)).all()
    return render(request, "boss/index.html", company=company, sites=sites)


@router.get("/company")
def company_form(request: Request, company: Company = Depends(current_company)):
    return render(request, "boss/company.html", company=company)


@router.post("/company")
def company_save(
    request: Request,
    name: str = Form(""),
    logo: UploadFile | None = File(None),
    company: Company = Depends(current_company),
    db: Session = Depends(get_db),
):
    name = name.strip()
    try:
        if not name:
            raise ValueError("missing")
        if len(name) > 100:
            raise ValueError("too_long")
        data = images.clean_image(logo, keep_alpha=True) if logo and logo.filename else None
    except ValueError as e:
        return render(request, "boss/company.html", status=400, company=company, error=str(e))
    old = company.logo if data else None
    if data:
        company.logo = images.store(company.id, data, "png")
    company.name = name
    db.commit()
    images.remove(old)
    return RedirectResponse("/app", 303)


@router.get("/logo")
def logo(company: Company = Depends(current_company)):
    if not company.logo:
        raise HTTPException(404)
    return FileResponse(config.DATA_DIR / company.logo, media_type="image/png")


def parse_site(name, address, tasks):
    values = {
        "name": " ".join(name.split()),
        "address": " ".join(address.split()),
        "tasks": [line.strip() for line in tasks.splitlines() if line.strip()],
    }
    if not all(values.values()):
        return values, "missing"
    if (len(values["name"]) > 100 or len(values["address"]) > 200 or len(values["tasks"]) > MAX_TASKS
            or any(len(task) > MAX_TASK for task in values["tasks"])):
        return values, "too_long"
    return values, None


@router.get("/sites/new")
def new_site_form(request: Request, company: Company = Depends(current_company)):
    return render(request, "boss/site.html", company=company, site=None, v={})


@router.post("/sites/new")
def new_site(
    request: Request,
    name: str = Form(""),
    address: str = Form(""),
    tasks: str = Form(""),
    company: Company = Depends(current_company),
    db: Session = Depends(get_db),
):
    values, error = parse_site(name, address, tasks)
    if error:
        return render(request, "boss/site.html", status=400, company=company, site=None, v=values, error=error)
    site = Site(company_id=company.id, qr_token=new_token(), **values)
    db.add(site)
    db.commit()
    return RedirectResponse(f"/app/sites/{site.id}?msg=saved", 303)


@router.get("/sites/{site_id}")
def site_form(request: Request, msg: str = "", site: Site = Depends(own_site),
              company: Company = Depends(current_company)):
    values = {"name": site.name, "address": site.address, "tasks": site.tasks}
    return render(request, "boss/site.html", company=company, site=site, v=values,
                  msg=msg if msg in ("saved", "renewed") else None)


@router.post("/sites/{site_id}")
def site_save(
    request: Request,
    name: str = Form(""),
    address: str = Form(""),
    tasks: str = Form(""),
    site: Site = Depends(own_site),
    company: Company = Depends(current_company),
    db: Session = Depends(get_db),
):
    values, error = parse_site(name, address, tasks)
    if error:
        return render(request, "boss/site.html", status=400, company=company, site=site, v=values, error=error)
    for key, value in values.items():
        setattr(site, key, value)
    db.commit()
    return RedirectResponse(f"/app/sites/{site.id}?msg=saved", 303)


@router.post("/sites/{site_id}/renew-qr")
def renew_qr(site: Site = Depends(own_site), db: Session = Depends(get_db)):
    site.qr_token = new_token()
    db.commit()
    return RedirectResponse(f"/app/sites/{site.id}?msg=renewed", 303)


@router.get("/sites/{site_id}/qr.pdf")
def qr(site: Site = Depends(own_site)):
    data = pdf.qr_pdf(site.name, site.address, f"{config.BASE_URL}/q/{site.qr_token}")
    return Response(data, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="qr-{site.id}.pdf"'})
