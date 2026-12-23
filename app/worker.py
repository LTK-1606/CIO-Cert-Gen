"""One job = one certificate: config -> template -> fill -> Drive -> cio."""
import hashlib
import re

from . import cio, config_store, drive, log, settings, templates
from .errors import PermanentError
from .fill import clean_text, fill_pdf


def validate_job(payload):
    """Checks the webhook body. Expected:
    {"template_key": "topbrain300", "id": "<cio id>", "attributes": {"first_name": "...", ...}}
    """
    if not isinstance(payload, dict):
        raise PermanentError("body must be a JSON object")
    template_key = str(payload.get("template_key") or "").strip()
    person_id = str(payload.get("id") or "").strip()
    attributes = payload.get("attributes")
    if not template_key:
        raise PermanentError("missing template_key")
    if not person_id:
        raise PermanentError("missing id")
    if not isinstance(attributes, dict):
        raise PermanentError("attributes must be a JSON object")
    return {"template_key": template_key, "id": person_id,
            "attributes": {str(k): ("" if v is None else str(v)) for k, v in attributes.items()}}


_UNSAFE = re.compile(r'[\\/:*?"<>|\x00-\x1f]+')


def render_pattern(pattern, context):
    """'{year_term}-{id}-{name}' -> 'Term 4 2026-123-Tan Wei Ling'. Values are made file-name safe."""
    def sub(m):
        key = m.group(1).strip()
        if key not in context:
            raise PermanentError(f"pattern {pattern!r} uses {{{key}}} but the job has no such value")
        return _UNSAFE.sub("-", context[key]).strip(" .-")
    return re.sub(r"\{([^{}]+)\}", sub, pattern)


def _status_attr(cfg_or_key):
    prefix = cfg_or_key["output_attribute"] if isinstance(cfg_or_key, dict) else f"{cfg_or_key}_cert"
    return f"{prefix}_status", f"{prefix}_url"


def process(job):
    cfg = config_store.get_template(job["template_key"])
    template = templates.get(cfg)

    values = {}
    for f in cfg["fields"]:
        value = clean_text(job["attributes"].get(f["attribute"]))
        if f["required"] and not value:
            raise PermanentError(f"required attribute {f['attribute']!r} (field {f['form_field']!r}) is empty")
        values[f["form_field"]] = value
    pdf = fill_pdf(template.data, values)

    context = {**job["attributes"], **values, "id": job["id"], "template_key": job["template_key"]}
    folder_parts = [p for p in (render_pattern(part, context) for part in cfg["folder_pattern"].split("/")) if p]
    file_name = (render_pattern(cfg["filename_pattern"], context).strip(" -.") or job["id"])[:200] + ".pdf"
    folder_id = drive.ensure_folder_path([settings.OUTPUT_ROOT_FOLDER, *folder_parts])

    # Same person + template + folder (e.g. same term) => same file, overwritten in place.
    cert_key = hashlib.sha256(f"{job['template_key']}|{job['id']}|{'/'.join(folder_parts)}".encode()).hexdigest()[:40]
    file = drive.upsert_pdf(folder_id, file_name, pdf, {
        "certKey": cert_key,
        "templateKey": job["template_key"][:60],
        "cioId": job["id"][:60],
        "templateVersion": template.version,
    })
    if settings.SET_PUBLIC_LINK:
        drive.make_public(file["id"])

    status_attr, url_attr = _status_attr(cfg)
    cio.update_attributes(job["id"], {url_attr: file["webViewLink"], status_attr: "done"})
    log.info("cert generated", person_id=job["id"], template_key=job["template_key"], file_id=file["id"],
             file_name=file_name, template_version=template.version)
    return file


def mark_failed(job, reason):
    """Best effort: tell cio the cert failed, so the campaign can branch on it."""
    try:
        try:
            cfg = config_store.get_template(job["template_key"])
        except Exception:
            cfg = job["template_key"]
        status_attr, _ = _status_attr(cfg)
        cio.update_attributes(job["id"], {status_attr: f"failed: {reason}"[:250]})
    except Exception as e:
        log.error("could not write failed status to cio", person_id=job.get("id"), error=str(e))
