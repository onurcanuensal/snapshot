import os
from pathlib import Path

APP_DIR = Path(__file__).parent
DATABASE_URL = os.getenv("DATABASE_URL", "postgresql+psycopg://doneshot:doneshot@localhost:5433/doneshot")
DATA_DIR = Path(os.getenv("DATA_DIR", APP_DIR.parent / "data"))
# Public address. It goes into QR codes and login links, so phones must be able to reach it.
BASE_URL = os.getenv("BASE_URL", "http://localhost:8000").rstrip("/")
# Without SMTP_HOST the login link is written to the log (local development).
SMTP_HOST = os.getenv("SMTP_HOST", "")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
MAIL_FROM = os.getenv("MAIL_FROM", "Doneshot <login@localhost>")

RETENTION_DAYS = {"free": 30, "pro": 365}
VISIT_HOURS = 24  # how long a started visit can be continued
MAX_PHOTOS = 20  # per visit and kind
