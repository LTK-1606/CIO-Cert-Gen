"""Cloud Tasks: queue a job, and check that /generate calls really come from the queue."""
import base64
import json
import threading
import time

import google.auth
import requests
from google.auth import jwt
from google.auth.transport.requests import AuthorizedSession

from . import settings

_session = None
_session_lock = threading.Lock()


def _authed_session():
    global _session
    with _session_lock:
        if _session is None:
            creds, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
            _session = AuthorizedSession(creds)
    return _session


def enqueue(job):
    if not settings.SERVICE_URL:
        raise RuntimeError("SERVICE_URL is not set")
    url = (f"https://cloudtasks.googleapis.com/v2/projects/{settings.PROJECT_ID}/locations/"
           f"{settings.TASKS_LOCATION}/queues/{settings.TASKS_QUEUE}/tasks")
    task = {"task": {"httpRequest": {
        "httpMethod": "POST",
        "url": f"{settings.SERVICE_URL}/generate",
        "headers": {"Content-Type": "application/json"},
        "body": base64.b64encode(json.dumps(job).encode()).decode(),
        "oidcToken": {"serviceAccountEmail": settings.TASKS_SA_EMAIL, "audience": settings.SERVICE_URL},
    }}}
    resp = _authed_session().post(url, json=task, timeout=20)
    resp.raise_for_status()
    return resp.json()["name"]


# --- verifying Cloud Tasks' OIDC token ---------------------------------------------------

_certs = {"value": None, "expires": 0.0}
_certs_lock = threading.Lock()


def _google_certs():
    with _certs_lock:
        if _certs["value"] is None or time.time() > _certs["expires"]:
            resp = requests.get("https://www.googleapis.com/oauth2/v1/certs", timeout=10)
            resp.raise_for_status()
            _certs["value"], _certs["expires"] = resp.json(), time.time() + 3600
        return _certs["value"]


def is_from_queue(authorization_header):
    if settings.SKIP_TASK_AUTH:
        return True
    if not (authorization_header or "").startswith("Bearer "):
        return False
    try:
        claims = jwt.decode(authorization_header[7:], certs=_google_certs(), audience=settings.SERVICE_URL)
    except Exception:
        return False
    return (claims.get("iss") in ("https://accounts.google.com", "accounts.google.com")
            and claims.get("email") == settings.TASKS_SA_EMAIL
            and claims.get("email_verified") is True)
