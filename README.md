# cio e-cert generator

Customer.io event → webhook → this service → PDF cert filled from a Drive template → saved to the
shared drive → Drive link written back to the person in cio.

```
cio webhook ──POST /enqueue──▶ Cloud Run ──▶ Cloud Tasks queue (throttled, retries)
                                                  │
                               POST /generate ◀───┘   one cert per call
                                   │
          config Sheet + template PDF (Drive) ──▶ fill form fields ──▶ upload to Certs/… (Drive)
                                                                        │
                                       cio Track API ◀── <template>_cert_id (Drive file ID)
```

- **Templates** are PDFs in the shared drive with named form fields (e.g. `name`, `level`, `school`,
  `year_term`). The field's box, alignment, max font size and colour control the layout.
- **Config** is a Google Sheet: which templates exist, and which cio attribute fills which field.
  Changes apply to the next cert.
- **Template cache** checks the template's content hash on every job, so a replaced template is
  used from the very next cert. Each cert records the template version it was made from.
- **Re-issue** for the same person + template + folder (e.g. same term) overwrites the same file,
  so the link doesn't change.
- **cio write-back** is one attribute, the cert's Drive file ID (e.g. `topbrain300_cert_id`).
  Link = `https://drive.google.com/file/d/<id>/view`.
- **Failures:** bad data or template problems fail at once; Drive or cio hiccups retry with backoff
  (10 attempts). Failures are not written to cio: the person simply gets no ID. Find them in the
  Cloud Run logs (`cert failed`).
- **Preview page** (`/preview`, team password) renders any template with sample values using the
  real generator, without saving anything or touching cio.

| Doc | For |
|---|---|
| [docs/DEPLOY.md](docs/DEPLOY.md) | One-time Google Cloud + cio setup, local testing |
| [docs/TEAM-GUIDE.md](docs/TEAM-GUIDE.md) | Adding, previewing and replacing templates, editing the config |

## Code

| Path | What |
|---|---|
| `main.py` | `/enqueue` (cio webhook) and `/generate` (Cloud Tasks) |
| `app/preview.py` | `/preview`: password-protected page to preview a template with sample values |
| `app/worker.py` | One job: config → template → fill → Drive → cio |
| `app/fill.py` | Fill form fields with the bundled font, shrink to fit, flatten |
| `app/templates.py` | Template fetch + version-checked cache + file-name check |
| `app/config_store.py` | Config Sheet (or local JSON) loader |
| `app/drive.py` | Drive/Sheets calls, output folders, overwrite-in-place upload |
| `app/cio.py` | Track API write-back |
| `app/tasks.py` | Cloud Tasks enqueue + verifying queue calls |
| `scripts/add_fields.py` | Add form fields to a PDF without Acrobat |
| `scripts/local_test.py` | Fill a local template to check it |

Tests (no Google or cio access needed): `python -m unittest discover tests`
