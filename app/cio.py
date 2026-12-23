"""Write attributes back to a Customer.io person via the Track API."""
from urllib.parse import quote

import requests

from . import log, settings

HOSTS = {"us": "https://track.customer.io", "eu": "https://track-eu.customer.io"}


class CioError(Exception):
    """cio rejected or failed the update; the job is retried."""


def update_attributes(person_id, attributes):
    if settings.CIO_DRY_RUN:
        log.info("cio dry run: would update person", person_id=person_id, attributes=attributes)
        return
    if not (settings.CIO_SITE_ID and settings.CIO_API_KEY):
        raise CioError("CIO_SITE_ID / CIO_API_KEY not set")
    url = f"{HOSTS[settings.CIO_REGION]}/api/v1/customers/{quote(str(person_id), safe='')}"
    resp = requests.put(url, json=attributes, auth=(settings.CIO_SITE_ID, settings.CIO_API_KEY), timeout=20)
    if resp.status_code >= 300:
        raise CioError(f"cio returned {resp.status_code}: {resp.text[:200]}")
