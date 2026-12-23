"""Run: python -m unittest discover tests   (no Google or cio access needed; those are faked)."""
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pypdf import PdfReader  # noqa: E402

from app import cio, config_store, drive, settings, templates, worker  # noqa: E402
from app.errors import PermanentError  # noqa: E402
from app.fill import field_names, fill_pdf  # noqa: E402

TEMPLATE = (ROOT / "samples" / "topbrain300-fields.pdf").read_bytes()
FIELDS = {"name": "Tan Wei Ling", "level": "Primary 4", "school": "Rosyth School", "year_term": "Term 4 2026"}
CONFIG = {
    "templates": [{"template_key": "topbrain300", "template_link": "1AbCdEfGhIjKlMnOpQrStUvWxYz",
                   "template_filename": "topbrain300.pdf", "output_attribute": "topbrain300_cert_id"}],
    "fields": [
        {"template_key": "topbrain300", "form_field": "name", "attribute": "first_name", "required": "TRUE"},
        {"template_key": "topbrain300", "form_field": "level", "attribute": "level", "required": ""},
        {"template_key": "topbrain300", "form_field": "school", "attribute": "school", "required": ""},
        {"template_key": "topbrain300", "form_field": "year_term", "attribute": "term", "required": "yes"},
    ],
}
JOB = {"template_key": "topbrain300", "id": "12345",
       "attributes": {"first_name": "Tan Wei Ling", "level": "Primary 4", "school": "Rosyth School", "term": "Term 4 2026"}}


class FillTests(unittest.TestCase):
    def test_fields_found(self):
        self.assertEqual(field_names(TEMPLATE), set(FIELDS))

    def test_fill_flattens_and_writes_text(self):
        out = fill_pdf(TEMPLATE, FIELDS)
        reader = PdfReader(io.BytesIO(out))
        self.assertNotIn("/AcroForm", reader.trailer["/Root"])
        self.assertFalse(reader.pages[0].get("/Annots"))
        text = reader.pages[0].extract_text()
        for value in FIELDS.values():
            self.assertIn(value, text)

    def test_unknown_field_is_permanent(self):
        with self.assertRaises(PermanentError):
            fill_pdf(TEMPLATE, {"nickname": "x"})

    def test_unsupported_characters_are_permanent(self):
        if os.path.exists(settings.FALLBACK_FONT_PATH):
            self.skipTest("fallback font installed")
        with self.assertRaises(PermanentError):
            fill_pdf(TEMPLATE, {"name": "陈伟玲"})


class PatternTests(unittest.TestCase):
    def test_render(self):
        ctx = {"year_term": "Term 4/2026", "id": "9", "name": 'A "B"'}
        self.assertEqual(worker.render_pattern("{year_term}-{id}-{name}", ctx), "Term 4-2026-9-A -B")

    def test_missing_placeholder(self):
        with self.assertRaises(PermanentError):
            worker.render_pattern("{nope}", {})


class FlowTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
        json.dump(CONFIG, tmp)
        tmp.close()
        self.addCleanup(os.unlink, tmp.name)
        patches = [
            mock.patch.object(settings, "CONFIG_FILE", tmp.name),
            mock.patch.object(settings, "SET_PUBLIC_LINK", False),
            mock.patch.object(drive, "get_meta", side_effect=lambda *_: dict(self.meta)),
            mock.patch.object(drive, "download", return_value=TEMPLATE),
            mock.patch.object(drive, "ensure_folder_path", return_value="FOLDER"),
            mock.patch.object(drive, "upsert_pdf", return_value={"id": "F1", "webViewLink": "https://drive/F1"}),
            mock.patch.object(cio, "update_attributes"),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        config_store._cache.update(version=None, config=None)
        templates._cache.clear()
        self.meta = {"id": "1AbCdEfGhIjKlMnOpQrStUvWxYz", "name": "topbrain300.pdf", "md5Checksum": "v1",
                     "mimeType": "application/pdf", "trashed": False}

    def test_happy_path(self):
        worker.process(worker.validate_job(JOB))
        folder_parts = drive.ensure_folder_path.call_args.args[0]
        self.assertEqual(folder_parts, ["Certs", "topbrain300", "Term 4 2026"])
        folder, name, pdf, props = drive.upsert_pdf.call_args.args
        self.assertEqual(name, "Term 4 2026-12345-Tan Wei Ling.pdf")
        self.assertEqual(props["templateVersion"], "v1")
        cio.update_attributes.assert_called_once_with(
            "12345", {"topbrain300_cert_id": "F1"})

    def test_output_attribute_default(self):
        cfg = config_store.build_config([{"template_key": "tb500"}], [])
        self.assertEqual(cfg["tb500"]["output_attribute"], "tb500_cert_id")

    def test_template_cache_follows_version(self):
        job = worker.validate_job(JOB)
        worker.process(job)
        worker.process(job)
        self.assertEqual(drive.download.call_count, 1)  # same version: cached
        self.meta["md5Checksum"] = "v2"  # template replaced in Drive
        worker.process(job)
        self.assertEqual(drive.download.call_count, 2)
        self.assertEqual(drive.upsert_pdf.call_args.args[3]["templateVersion"], "v2")

    def test_wrong_template_name(self):
        self.meta["name"] = "something-else.pdf"
        with self.assertRaises(PermanentError):
            worker.process(worker.validate_job(JOB))

    def test_required_attribute_missing(self):
        job = worker.validate_job({**JOB, "attributes": {**JOB["attributes"], "first_name": "  "}})
        with self.assertRaises(PermanentError):
            worker.process(job)


class EndpointTests(FlowTests):
    def setUp(self):
        super().setUp()
        import main
        self.client = main.app.test_client()
        for name, value in (("WEBHOOK_SECRET", "s3cret"), ("SKIP_TASK_AUTH", True), ("MAX_ATTEMPTS", 3)):
            p = mock.patch.object(settings, name, value)
            p.start()
            self.addCleanup(p.stop)

    def test_enqueue_requires_secret(self):
        self.assertEqual(self.client.post("/enqueue", json=JOB).status_code, 401)

    def test_enqueue_queues(self):
        with mock.patch("app.tasks.enqueue", return_value="projects/p/locations/l/queues/q/tasks/T1") as enq:
            r = self.client.post("/enqueue", json=JOB, headers={"Authorization": "Bearer s3cret"})
        self.assertEqual(r.status_code, 202)
        enq.assert_called_once()

    def test_enqueue_rejects_bad_body(self):
        r = self.client.post("/enqueue", json={"id": "1"}, headers={"Authorization": "Bearer s3cret"})
        self.assertEqual(r.status_code, 400)

    def test_generate_retries_then_gives_up(self):
        drive.upsert_pdf.side_effect = RuntimeError("drive 503")
        r = self.client.post("/generate", json=JOB, headers={"X-CloudTasks-TaskRetryCount": "0"})
        self.assertEqual(r.status_code, 500)  # Cloud Tasks will retry
        r = self.client.post("/generate", json=JOB, headers={"X-CloudTasks-TaskRetryCount": "2"})
        self.assertEqual(r.status_code, 200)  # final attempt: stop, logged only
        cio.update_attributes.assert_not_called()

    def test_generate_permanent_failure_not_retried(self):
        self.meta["trashed"] = True
        r = self.client.post("/generate", json=JOB)
        self.assertEqual(r.status_code, 200)  # not retried
        cio.update_attributes.assert_not_called()  # failures are not written to cio


class PreviewTests(FlowTests):
    def setUp(self):
        super().setUp()
        import base64
        import main
        self.client = main.app.test_client()
        p = mock.patch.object(settings, "PREVIEW_PASSWORD", "team-pw")
        p.start()
        self.addCleanup(p.stop)
        self.auth = {"Authorization": "Basic " + base64.b64encode(b"any:team-pw").decode()}

    def test_password_required(self):
        r = self.client.get("/preview")
        self.assertEqual(r.status_code, 401)
        self.assertIn("Basic", r.headers["WWW-Authenticate"])

    def test_disabled_without_password(self):
        with mock.patch.object(settings, "PREVIEW_PASSWORD", None):
            self.assertEqual(self.client.get("/preview", headers=self.auth).status_code, 404)

    def test_form_lists_fields(self):
        r = self.client.get("/preview?template_key=topbrain300", headers=self.auth)
        self.assertEqual(r.status_code, 200)
        for name in FIELDS:
            self.assertIn(f'name="f:{name}"', r.text)
        self.assertIn("first_name", r.text)  # shows the mapped cio attribute

    def test_render_pdf_without_saving(self):
        form = {"template_key": "topbrain300", **{f"f:{k}": v for k, v in FIELDS.items()}}
        r = self.client.post("/preview", data=form, headers=self.auth)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.mimetype, "application/pdf")
        self.assertIn("Tan Wei Ling", PdfReader(io.BytesIO(r.data)).pages[0].extract_text())
        drive.upsert_pdf.assert_not_called()
        cio.update_attributes.assert_not_called()

    def test_render_error_page(self):
        self.meta["name"] = "wrong.pdf"
        r = self.client.post("/preview", data={"template_key": "topbrain300"}, headers=self.auth)
        self.assertEqual(r.status_code, 422)
        self.assertIn("expected", r.text)


if __name__ == "__main__":
    unittest.main()
