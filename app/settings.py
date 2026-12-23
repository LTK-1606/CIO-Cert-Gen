"""All runtime settings come from environment variables (see .env.example)."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _env(name, default=None):
    value = os.environ.get(name, default)
    return value.strip() if isinstance(value, str) else value


def _bool(name, default=False):
    return _env(name, str(default)).lower() in ("1", "true", "yes", "on")


# --- Google ---------------------------------------------------------------
PROJECT_ID = _env("PROJECT_ID", "top-brain-300")
SHARED_DRIVE_ID = _env("SHARED_DRIVE_ID", "0AHRbhwcXiHYEUk9PVA")
OUTPUT_ROOT_FOLDER = _env("OUTPUT_ROOT_FOLDER", "Certs")  # folder at the shared drive root
CONFIG_SHEET_ID = _env("CONFIG_SHEET_ID")  # Google Sheet holding templates + fields tabs
CONFIG_FILE = _env("CONFIG_FILE")  # local JSON alternative to the Sheet (testing)
SET_PUBLIC_LINK = _bool("SET_PUBLIC_LINK", False)  # per-file "anyone with link" permission

# --- Queue (Cloud Tasks) --------------------------------------------------
# ENQUEUE_MODE=tasks in production; "inline" processes the job inside /enqueue (local testing only)
ENQUEUE_MODE = _env("ENQUEUE_MODE", "tasks")
TASKS_LOCATION = _env("TASKS_LOCATION", "asia-southeast1")
TASKS_QUEUE = _env("TASKS_QUEUE", "cert-gen")
SERVICE_URL = (_env("SERVICE_URL") or "").rstrip("/")  # public Cloud Run URL of this service
TASKS_SA_EMAIL = _env("TASKS_SA_EMAIL", "tb300-cert-bot@top-brain-300.iam.gserviceaccount.com")
MAX_ATTEMPTS = int(_env("MAX_ATTEMPTS", "10"))  # keep equal to the queue's --max-attempts
SKIP_TASK_AUTH = _bool("SKIP_TASK_AUTH", False)  # local testing only

# --- Customer.io ------------------------------------------------------------
WEBHOOK_SECRET = _env("WEBHOOK_SECRET")
CIO_SITE_ID = _env("CIO_SITE_ID")
CIO_API_KEY = _env("CIO_API_KEY")
CIO_REGION = _env("CIO_REGION", "us")  # "us" or "eu"
CIO_DRY_RUN = _bool("CIO_DRY_RUN", False)  # log instead of calling cio

# --- Preview page ---------------------------------------------------------
PREVIEW_PASSWORD = _env("PREVIEW_PASSWORD")  # unset = /preview disabled

# --- Fonts ----------------------------------------------------------------
FONT_PATH = _env("FONT_PATH", str(ROOT / "fonts" / "CharisSIL-Bold.ttf"))
# Optional TrueType (.ttf, glyf outlines) font used when a value has characters the
# main font lacks, e.g. Chinese names. Not bundled: see docs/TEAM-GUIDE.md.
FALLBACK_FONT_PATH = _env("FALLBACK_FONT_PATH", str(ROOT / "fonts" / "fallback.ttf"))
