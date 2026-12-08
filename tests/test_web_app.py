import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import web_app
from test_extract_invoice import generate_pdf, write_pdf
from web_app import ROOT, app


class InvoiceApiTest(unittest.TestCase):
    def setUp(self):
        credentials = patch.dict(os.environ, {
            "INVOICE_DEMO_USERNAME": "demo", "INVOICE_DEMO_PASSWORD": "test-password",
        })
        credentials.start()
        self.addCleanup(credentials.stop)
        self.client = TestClient(app)
        self.client.auth = ("demo", "test-password")
        self.addCleanup(self.client.close)

    def upload(self, contents, name="invoice.pdf"):
        return self.client.post(
            "/api/extract", files={"file": (name, contents, "application/pdf")},
        )

    def test_sample_through_web_routes(self):
        page = self.client.get("/")
        self.assertEqual(page.status_code, 200)
        for label in ("list demos", "Run command", "Download JSON", "Download PDF report"):
            self.assertIn(label, page.text)

        sample = self.client.get("/sample.pdf")
        self.assertEqual(sample.status_code, 200)
        self.assertEqual(sample.headers["content-type"], "application/pdf")
        result = self.upload(sample.content)
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json(), {
            "vendor_name": "Cedar Office Supply",
            "invoice_number": "INV-001",
            "invoice_date": "2026-12-08",
            "currency": "USD",
            "total_amount_due": "125.50",
        })

    def test_both_demos_extract_their_own_sample_on_every_run(self):
        listing = self.client.get("/api/demos")
        self.assertEqual(listing.json(), [
            {"id": 1, "filename": "demo-invoice.pdf"},
            {"id": 2, "filename": "unseen-layout.pdf"},
        ])
        expected = [
            {
                "vendor_name": "Cedar Office Supply",
                "invoice_number": "INV-001",
                "invoice_date": "2026-12-08",
                "currency": "USD",
                "total_amount_due": "125.50",
            },
            json.loads((ROOT / "samples/unseen-layout.expected.json").read_bytes()),
        ]
        with patch("web_app.run_extractor", wraps=web_app.run_extractor) as run:
            for number in (1, 2, 1, 2):
                result = self.client.post(f"/api/demos/{number}/extract")
                self.assertEqual(result.status_code, 200)
                self.assertEqual(result.json(), expected[number - 1])
            self.assertEqual(run.call_count, 4)
        self.assertNotEqual(*expected)
        self.assertEqual(self.client.post("/api/demos/9/extract").status_code, 404)

    def test_downloads_match_uploaded_result(self):
        with TemporaryDirectory() as directory:
            pdf = Path(directory) / "no-currency.pdf"
            generate_pdf(pdf, "INV-002", "50.25", None)
            upload = self.upload(pdf.read_bytes(), pdf.name)
            self.assertEqual(upload.status_code, 200)
            report = {"filename": pdf.name, "fields": upload.json()}

            exported_json = self.client.post("/api/download/json", json=report)
            self.assertEqual(exported_json.status_code, 200)
            self.assertIn("attachment", exported_json.headers["content-disposition"])
            self.assertEqual(exported_json.json(), report["fields"])

            exported_pdf = self.client.post("/api/download/pdf", json=report)
            self.assertEqual(exported_pdf.status_code, 200)
            self.assertIn("attachment", exported_pdf.headers["content-disposition"])
            report_pdf = Path(directory) / "report.pdf"
            report_pdf.write_bytes(exported_pdf.content)
            text = subprocess.run(
                ["gs", "-q", "-dSAFER", "-dBATCH", "-dNOPAUSE", "-sDEVICE=txtwrite",
                 "-sOutputFile=-", str(report_pdf)],
                capture_output=True, text=True, check=True,
            ).stdout
            self.assertIn('Source filename: "no-currency.pdf"', text)
            for field, value in report["fields"].items():
                self.assertIn(f"{field}: {json.dumps(value)}", text)

    def test_all_demo_routes_require_credentials(self):
        for method, route in [
            ("GET", "/"), ("GET", "/assets/demo.js"), ("GET", "/sample.pdf"),
            ("GET", "/api/demos"), ("POST", "/api/extract"),
            ("POST", "/api/demos/1/extract"), ("POST", "/api/download/json"),
            ("POST", "/api/download/pdf"),
        ]:
            with self.subTest(route=route):
                response = self.client.request(method, route, auth=("demo", "incorrect"))
                self.assertEqual(response.status_code, 401)
                self.assertTrue(response.headers["www-authenticate"].startswith("Basic"))
        with patch.dict(os.environ, {"INVOICE_DEMO_PASSWORD": ""}):
            self.assertEqual(self.client.get("/").status_code, 503)

    def test_missing_field_is_null(self):
        with TemporaryDirectory() as directory:
            pdf = Path(directory) / "no-currency.pdf"
            generate_pdf(pdf, "INV-002", "50.25", None)
            response = self.upload(pdf.read_bytes())
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.json()["currency"])

    def test_requires_one_pdf(self):
        self.assertEqual(self.client.post("/api/extract").status_code, 415)
        self.assertEqual(self.upload(b"plain text").status_code, 415)
        duplicate = self.client.post("/api/extract", files=[
            ("file", ("a.pdf", b"%PDF-", "application/pdf")),
            ("file", ("b.pdf", b"%PDF-", "application/pdf")),
        ])
        self.assertEqual(duplicate.status_code, 400)

    def test_unreadable_or_textless_pdf(self):
        self.assertEqual(self.upload(b"%PDF-1.4\ninvalid").status_code, 422)
        with TemporaryDirectory() as directory:
            pdf = Path(directory) / "blank.pdf"
            write_pdf(pdf, [])
            response = self.upload(pdf.read_bytes())
        self.assertEqual(response.status_code, 422)
        self.assertIn("selectable text", response.json()["detail"])

    def test_size_limit(self):
        with patch("web_app.MAX_PDF_BYTES", 10):
            self.assertEqual(self.upload(b"%PDF-" + b"x" * 6).status_code, 413)

    def test_size_limit_without_content_length(self):
        def body():
            yield b"--invoice\r\nContent-Disposition: form-data; name=\"file\"; filename=\"a.pdf\"\r\n\r\n"
            yield b"%PDF-" + b"x" * (5 * 1024 * 1024 + 64 * 1024)
            yield b"\r\n--invoice--\r\n"

        response = self.client.post("/api/extract", content=body(), headers={
            "Content-Type": "multipart/form-data; boundary=invoice",
        })
        self.assertEqual(response.status_code, 413)

    def test_timeout_cleans_up_request_directories(self):
        paths = []

        def time_out(pdf):
            self.assertTrue(pdf.is_file())
            paths.append(pdf.parent)
            raise subprocess.TimeoutExpired("extract_invoice.py", 10)

        with patch("web_app.run_extractor", side_effect=time_out):
            for _ in range(2):
                response = self.upload(b"%PDF-1.4")
                self.assertEqual(response.status_code, 504)
                self.assertIn("too long", response.json()["detail"])
        self.assertEqual(len(set(paths)), 2)
        self.assertTrue(all(not path.exists() for path in paths))
