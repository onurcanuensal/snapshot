from datetime import timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app import config, images
from app.db import Company, LoginSession, LoginToken, Site, Visit, engine, now


def cleanup():
    """Delete visits past their plan's retention period and expired logins."""
    with Session(engine) as db:
        for plan, days in config.RETENTION_DAYS.items():
            old = db.scalars(
                select(Visit).join(Site, Visit.site_id == Site.id).join(Company, Site.company_id == Company.id)
                .where(Company.plan == plan, Visit.started_at < now() - timedelta(days=days))
            ).all()
            files = [photo.path for visit in old for photo in visit.photos]
            for visit in old:
                db.delete(visit)
            db.commit()
            for path in files:
                images.remove(path)
        db.execute(delete(LoginToken).where(LoginToken.expires_at < now()))
        db.execute(delete(LoginSession).where(LoginSession.expires_at < now()))
        db.commit()
