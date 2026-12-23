"""Fetch templates from Drive, with a cache that can never serve an outdated version.

Every job asks Drive for the template file's current content hash (md5Checksum), a small
metadata call. The cached copy is used only if the hash matches; otherwise the new
version is downloaded first. The hash is also stamped on each certificate.
"""
import threading
from collections import namedtuple

from googleapiclient.errors import HttpError

from . import drive
from .errors import PermanentError

Template = namedtuple("Template", "file_id name version data")

_cache = {}  # file_id -> Template
_locks = {}
_locks_lock = threading.Lock()


def _lock_for(file_id):
    with _locks_lock:
        return _locks.setdefault(file_id, threading.Lock())


def get(template_cfg):
    file_id = drive.file_id_from_link(template_cfg["template_link"])
    try:
        meta = drive.get_meta(file_id, "id, name, md5Checksum, mimeType, trashed")
    except HttpError as e:
        if e.resp.status == 404:
            raise PermanentError(f"template {file_id} not found, or not shared with the service account")
        raise
    if meta.get("trashed"):
        raise PermanentError(f"template {meta['name']!r} is in the trash")
    if meta.get("mimeType") != "application/pdf":
        raise PermanentError(f"template {meta['name']!r} is not a PDF ({meta.get('mimeType')})")
    expected = template_cfg.get("template_filename", "").strip()
    if expected and meta["name"].strip() != expected:
        raise PermanentError(f"template link points to {meta['name']!r}, expected {expected!r}")

    version = meta["md5Checksum"]
    with _lock_for(file_id):
        cached = _cache.get(file_id)
        if cached is None or cached.version != version:
            cached = Template(file_id, meta["name"], version, drive.download(file_id))
            _cache[file_id] = cached
    return cached
