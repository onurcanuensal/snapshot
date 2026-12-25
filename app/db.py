from datetime import datetime, timedelta, timezone

from sqlalchemy import DateTime, ForeignKey, String, Text, create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship

from app import config

engine = create_engine(config.DATABASE_URL, pool_pre_ping=True)


def now():
    return datetime.now(timezone.utc)


def get_db():
    with Session(engine, expire_on_commit=False) as db:
        yield db


class Base(DeclarativeBase):
    type_annotation_map = {datetime: DateTime(timezone=True)}


class Company(Base):
    __tablename__ = "companies"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    name: Mapped[str] = mapped_column(String(100), default="")
    logo: Mapped[str | None] = mapped_column(String(100))
    plan: Mapped[str] = mapped_column(String(10), default="free")
    created_at: Mapped[datetime] = mapped_column(default=now)


class LoginToken(Base):
    __tablename__ = "login_tokens"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    email: Mapped[str] = mapped_column(String(254))
    expires_at: Mapped[datetime]


class LoginSession(Base):
    __tablename__ = "sessions"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"))
    expires_at: Mapped[datetime]


class Site(Base):
    """A cleaning object, e.g. "Büro Müller"."""
    __tablename__ = "sites"
    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    address: Mapped[str] = mapped_column(String(200))
    tasks: Mapped[list] = mapped_column(JSONB, default=list)
    qr_token: Mapped[str] = mapped_column(String(64), unique=True)


class Visit(Base):
    __tablename__ = "visits"
    id: Mapped[int] = mapped_column(primary_key=True)
    site_id: Mapped[int] = mapped_column(ForeignKey("sites.id", ondelete="CASCADE"), index=True)
    token: Mapped[str] = mapped_column(String(64), unique=True)
    worker_name: Mapped[str] = mapped_column(String(80))
    tasks: Mapped[list] = mapped_column(JSONB)  # copy of the site's tasks: [{title, done}]
    note: Mapped[str] = mapped_column(Text, default="")
    started_at: Mapped[datetime] = mapped_column(default=now)
    finished_at: Mapped[datetime | None]
    photos: Mapped[list["Photo"]] = relationship(order_by="Photo.id", cascade="all, delete-orphan")

    @property
    def expired(self):
        return self.started_at < now() - timedelta(hours=config.VISIT_HOURS)


class Photo(Base):
    __tablename__ = "photos"
    id: Mapped[int] = mapped_column(primary_key=True)
    visit_id: Mapped[int] = mapped_column(ForeignKey("visits.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(6))  # before | after
    path: Mapped[str] = mapped_column(String(100))  # relative to DATA_DIR, never public
