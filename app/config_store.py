"""The team-editable config: which templates exist and which cio attribute fills which field.

Source is a Google Sheet (CONFIG_SHEET_ID) with two tabs, or a local JSON file
(CONFIG_FILE) for testing. The Sheet's Drive version is checked on every job, so an edit
applies to the very next certificate.

Tab "templates": template_key | template_link | template_filename | filename_pattern | folder_pattern | output_attribute
Tab "fields":    template_key | form_field | attribute | required
"""
import json
import os
import threading

from . import drive, settings
from .errors import PermanentError

DEFAULTS = {
    "filename_pattern": "{year_term}-{id}-{name}",
    "folder_pattern": "{template_key}/{year_term}",
}

_lock = threading.Lock()
_cache = {"version": None, "config": None}


def _truthy(value):
    return str(value).strip().lower() in ("true", "yes", "y", "1", "x", "✓")


def _rows(values):
    """Sheet rows (first row = headers) -> list of dicts with lowercase keys."""
    if not values:
        return []
    headers = [h.strip().lower() for h in values[0]]
    return [
        {h: (row[i].strip() if i < len(row) else "") for i, h in enumerate(headers)}
        for row in values[1:] if any(cell.strip() for cell in row)
    ]


def build_config(template_rows, field_rows):
    config = {}
    for row in template_rows:
        key = row.get("template_key", "")
        if not key:
            continue
        config[key] = {
            "template_key": key,
            "template_link": row.get("template_link", ""),
            "template_filename": row.get("template_filename", ""),
            "filename_pattern": row.get("filename_pattern") or DEFAULTS["filename_pattern"],
            "folder_pattern": row.get("folder_pattern") or DEFAULTS["folder_pattern"],
            "output_attribute": row.get("output_attribute") or f"{key}_cert_id",
            "fields": [],
        }
    for row in field_rows:
        key = row.get("template_key", "")
        if key in config and row.get("form_field") and row.get("attribute"):
            config[key]["fields"].append({
                "form_field": row["form_field"],
                "attribute": row["attribute"],
                "required": _truthy(row.get("required", "")),
            })
    return config


def _load_from_sheet():
    result = drive.sheets().spreadsheets().values().batchGet(
        spreadsheetId=settings.CONFIG_SHEET_ID, ranges=["templates", "fields"],
    ).execute()
    templates, fields = (r.get("values", []) for r in result["valueRanges"])
    return build_config(_rows(templates), _rows(fields))


def _load_from_file():
    with open(settings.CONFIG_FILE, encoding="utf-8") as f:
        data = json.load(f)
    as_str = lambda rows: [{k: str(v) for k, v in r.items()} for r in rows]
    return build_config(as_str(data["templates"]), as_str(data["fields"]))


def load():
    if settings.CONFIG_FILE:
        version, loader = os.path.getmtime(settings.CONFIG_FILE), _load_from_file
    elif settings.CONFIG_SHEET_ID:
        version = drive.get_meta(settings.CONFIG_SHEET_ID, "version")["version"]
        loader = _load_from_sheet
    else:
        raise RuntimeError("set CONFIG_SHEET_ID (or CONFIG_FILE for local testing)")
    with _lock:
        if _cache["version"] != version:
            _cache["config"], _cache["version"] = loader(), version
        return _cache["config"]


def get_template(template_key):
    config = load()
    if template_key not in config:
        raise PermanentError(f"unknown template_key {template_key!r} (configured: {', '.join(sorted(config))})")
    return config[template_key]
