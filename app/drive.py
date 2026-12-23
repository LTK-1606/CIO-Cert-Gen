"""Google Drive and Sheets access, as the service account (Cloud Run) or ADC (local)."""
import io
import re
import threading

import google.auth
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseDownload, MediaIoBaseUpload

from . import settings
from .errors import PermanentError

SCOPES = [
    "https://www.googleapis.com/auth/drive",
    "https://www.googleapis.com/auth/spreadsheets.readonly",
]
FOLDER_MIME = "application/vnd.google-apps.folder"
_ALL_DRIVES = {"supportsAllDrives": True}
_LIST_ARGS = {"corpora": "drive", "includeItemsFromAllDrives": True, "supportsAllDrives": True}

_creds = None
_creds_lock = threading.Lock()
_local = threading.local()  # googleapiclient objects are not thread-safe: one per thread


def credentials():
    global _creds
    with _creds_lock:
        if _creds is None:
            _creds, _ = google.auth.default(scopes=SCOPES)
    return _creds


def drive():
    if not hasattr(_local, "drive"):
        _local.drive = build("drive", "v3", credentials=credentials(), cache_discovery=False)
    return _local.drive


def sheets():
    if not hasattr(_local, "sheets"):
        _local.sheets = build("sheets", "v4", credentials=credentials(), cache_discovery=False)
    return _local.sheets


def file_id_from_link(link):
    """Accepts a Drive/Docs link or a bare file ID."""
    link = (link or "").strip()
    for pattern in (r"/d/([-\w]{20,})", r"/folders/([-\w]{20,})", r"[?&]id=([-\w]{20,})"):
        m = re.search(pattern, link)
        if m:
            return m.group(1)
    if re.fullmatch(r"[-\w]{20,}", link):
        return link
    raise PermanentError(f"not a Google Drive link or file ID: {link!r}")


def _q(value):
    return value.replace("\\", "\\\\").replace("'", "\\'")


def get_meta(file_id, fields):
    return drive().files().get(fileId=file_id, fields=fields, **_ALL_DRIVES).execute()


def download(file_id):
    buf = io.BytesIO()
    downloader = MediaIoBaseDownload(buf, drive().files().get_media(fileId=file_id, **_ALL_DRIVES))
    done = False
    while not done:
        _, done = downloader.next_chunk()
    return buf.getvalue()


# --- output folders ---------------------------------------------------------------

_folder_cache = {}
_folder_lock = threading.Lock()


def ensure_folder_path(parts):
    """Find or create nested folders under the shared drive root; returns the last folder's ID.

    Creation is serialised in-process; the service runs as a single instance, so two jobs
    never race to create the same folder.
    """
    key = "/".join(parts)
    with _folder_lock:
        if key in _folder_cache:
            return _folder_cache[key]
        parent = settings.SHARED_DRIVE_ID
        for i, name in enumerate(parts):
            sub_key = "/".join(parts[: i + 1])
            if sub_key in _folder_cache:
                parent = _folder_cache[sub_key]
                continue
            found = drive().files().list(
                q=f"name = '{_q(name)}' and '{parent}' in parents and mimeType = '{FOLDER_MIME}' and trashed = false",
                driveId=settings.SHARED_DRIVE_ID, fields="files(id)", pageSize=1, **_LIST_ARGS,
            ).execute().get("files", [])
            if found:
                parent = found[0]["id"]
            else:
                parent = drive().files().create(
                    body={"name": name, "mimeType": FOLDER_MIME, "parents": [parent]},
                    fields="id", **_ALL_DRIVES,
                ).execute()["id"]
            _folder_cache[sub_key] = parent
        return parent


# --- certificates -----------------------------------------------------------------

_key_locks = [threading.Lock() for _ in range(64)]


def upsert_pdf(folder_id, name, pdf_bytes, app_properties):
    """Create the cert, or overwrite the existing one with the same certKey (same file, same link)."""
    cert_key = app_properties["certKey"]
    with _key_locks[hash(cert_key) % len(_key_locks)]:
        existing = drive().files().list(
            q=f"appProperties has {{ key='certKey' and value='{_q(cert_key)}' }} and trashed = false",
            driveId=settings.SHARED_DRIVE_ID, fields="files(id)", pageSize=1, **_LIST_ARGS,
        ).execute().get("files", [])
        media = MediaIoBaseUpload(io.BytesIO(pdf_bytes), mimetype="application/pdf", resumable=False)
        if existing:
            return drive().files().update(
                fileId=existing[0]["id"], body={"name": name, "appProperties": app_properties},
                media_body=media, fields="id, webViewLink", **_ALL_DRIVES,
            ).execute()
        return drive().files().create(
            body={"name": name, "parents": [folder_id], "mimeType": "application/pdf",
                  "appProperties": app_properties},
            media_body=media, fields="id, webViewLink", **_ALL_DRIVES,
        ).execute()


def make_public(file_id):
    drive().permissions().create(
        fileId=file_id, body={"type": "anyone", "role": "reader"}, fields="id", **_ALL_DRIVES,
    ).execute()
