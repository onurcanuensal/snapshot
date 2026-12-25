"""The phone page behind a QR code. No login: the long tokens in the URL are the key."""
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, RedirectResponse, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import config, images
from app.db import Photo, Site, Visit, get_db, now
from app.security import allow, new_token
from app.web import client_ip, render, set_private_cookie

router = APIRouter(prefix="/q")
KINDS = ("before", "after")


def get_site(qr_token: str, db: Session = Depends(get_db)):
    site = db.scalar(select(Site).where(Site.qr_token == qr_token))
    if not site:
        raise HTTPException(404)
    return site


def get_visit(visit_token: str, site: Site = Depends(get_site), db: Session = Depends(get_db)):
    visit = db.scalar(select(Visit).where(Visit.token == visit_token, Visit.site_id == site.id))
    if not visit:
        raise HTTPException(404)
    return visit


def open_visit(visit: Visit = Depends(get_visit)):
    """For every change: finished and expired visits are read-only."""
    if visit.finished_at or visit.expired:
        raise HTTPException(409, "closed")
    return visit


@router.get("/{qr_token}")
def start_form(request: Request, new: bool = False, site: Site = Depends(get_site), db: Session = Depends(get_db)):
    token = request.cookies.get(f"visit_{site.id}")
    if token and not new:
        visit = db.scalar(select(Visit).where(Visit.token == token, Visit.site_id == site.id))
        if visit and not visit.finished_at and not visit.expired:
            return RedirectResponse(f"/q/{site.qr_token}/{visit.token}", 303)
    return render(request, "worker/start.html", True, site=site)


@router.post("/{qr_token}")
def start(request: Request, name: str = Form(""), site: Site = Depends(get_site), db: Session = Depends(get_db)):
    name = " ".join(name.split())[:80]
    if not name:
        return render(request, "worker/start.html", True, 400, site=site)
    if not allow(f"start:{client_ip(request)}", 30, 3600):
        return render(request, "worker/start.html", True, 429, site=site, error="rate")
    visit = Visit(site_id=site.id, token=new_token(), worker_name=name,
                  tasks=[{"title": title, "done": False} for title in site.tasks])
    db.add(visit)
    db.commit()
    response = RedirectResponse(f"/q/{site.qr_token}/{visit.token}", 303)
    set_private_cookie(response, f"visit_{site.id}", visit.token, config.VISIT_HOURS * 3600, path="/q/")
    return response


@router.get("/{qr_token}/{visit_token}")
def visit_page(request: Request, site: Site = Depends(get_site), visit: Visit = Depends(get_visit)):
    if visit.finished_at or visit.expired:
        return render(request, "worker/done.html", True, site=site, visit=visit)
    return render(request, "worker/visit.html", True, site=site, visit=visit,
                  base=f"/q/{site.qr_token}/{visit.token}")


def photo_grid(request, db, site, visit, kind, error=None):
    db.refresh(visit, ["photos"])
    return render(request, "worker/_photos.html", True, visit=visit, kind=kind, error=error,
                  base=f"/q/{site.qr_token}/{visit.token}")


@router.post("/{qr_token}/{visit_token}/photo/{kind}")
def add_photo(
    request: Request,
    kind: str,
    photo: UploadFile = File(...),
    site: Site = Depends(get_site),
    visit: Visit = Depends(open_visit),
    db: Session = Depends(get_db),
):
    if kind not in KINDS:
        raise HTTPException(404)
    # Errors come back as part of the grid (status 200), so HTMX shows them.
    if not allow(f"upload:{visit.id}", 100, 600):
        return photo_grid(request, db, site, visit, kind, "rate")
    if sum(p.kind == kind for p in visit.photos) >= config.MAX_PHOTOS:
        return photo_grid(request, db, site, visit, kind, "too_many")
    try:
        data = images.clean_image(photo)
    except ValueError as e:
        return photo_grid(request, db, site, visit, kind, str(e))
    db.add(Photo(visit_id=visit.id, kind=kind, path=images.store(site.company_id, data, "jpg")))
    db.commit()
    return photo_grid(request, db, site, visit, kind)


def get_photo(photo_id: int, visit: Visit = Depends(get_visit)):
    photo = next((p for p in visit.photos if p.id == photo_id), None)
    if not photo:
        raise HTTPException(404)
    return photo


@router.get("/{qr_token}/{visit_token}/photo/{photo_id}")
def show_photo(photo: Photo = Depends(get_photo), visit: Visit = Depends(open_visit)):
    return FileResponse(config.DATA_DIR / photo.path, media_type="image/jpeg",
                        headers={"Cache-Control": "private, max-age=3600"})


@router.post("/{qr_token}/{visit_token}/photo/{photo_id}/delete")
def delete_photo(
    request: Request,
    photo: Photo = Depends(get_photo),
    site: Site = Depends(get_site),
    visit: Visit = Depends(open_visit),
    db: Session = Depends(get_db),
):
    kind, path = photo.kind, photo.path
    db.delete(photo)
    db.commit()
    images.remove(path)
    return photo_grid(request, db, site, visit, kind)


def apply_form(visit, done, note):
    visit.tasks = [{"title": task["title"], "done": i in done} for i, task in enumerate(visit.tasks)]
    visit.note = note.replace("\r\n", "\n").strip()[:1000]


@router.post("/{qr_token}/{visit_token}/save")
def save(done: list[int] = Form([]), note: str = Form(""), visit: Visit = Depends(open_visit),
         db: Session = Depends(get_db)):
    apply_form(visit, done, note)
    db.commit()
    return Response(status_code=204)


@router.post("/{qr_token}/{visit_token}/finish")
def finish(done: list[int] = Form([]), note: str = Form(""), site: Site = Depends(get_site),
           visit: Visit = Depends(get_visit), db: Session = Depends(get_db)):
    if not visit.finished_at and not visit.expired:  # a double tap must not move the time
        apply_form(visit, done, note)
        visit.finished_at = now()
        db.commit()
    return RedirectResponse(f"/q/{site.qr_token}/{visit.token}", 303)
