# Extract an invoice

Install Python 3.10 or later and make Ghostscript (`gs`) available on your PATH. From the directory where you want the `output/` folder, run the CLI with one PDF path.

```sh
python3 extract_invoice.py path/to/invoice-a.pdf
```

The CLI prints `output/invoice-a.json` after saving it. A successful rerun replaces the file.

## Supported invoices

Use an English-language PDF with selectable text. Extraction runs locally with Python and Ghostscript. Shared invoice labels work with values immediately after the label or aligned to its right in a separate column. Scanned invoices require OCR, which is outside this version's scope.

```text
Vendor: Cedar Office Supply
Invoice Number: INV-001
Invoice Date: 2026-12-08
Currency: USD
Total Amount Due: 125.50
```

```json
{
  "vendor_name": "Cedar Office Supply",
  "invoice_number": "INV-001",
  "invoice_date": "2026-12-08",
  "currency": "USD",
  "total_amount_due": "125.50"
}
```

Fields that are missing or cannot be identified reliably become `null`. A clearly labeled outstanding balance takes precedence over the invoice total. Dates are written as `YYYY-MM-DD`. Ambiguous numeric dates use day/month/year unless the invoice provides evidence for another order. Currency is written as a three-letter code, with bare `$` defaulting to `USD` unless the invoice identifies another currency. Amounts are written as decimal strings.

## Run the test

From the project folder, run:

```sh
python3 -B -m unittest discover -s tests -p test_extract_invoice.py -v
```

The tests run the CLI against the demo and generated selectable-text invoices, including a two-column layout with different subtotal and amount due values.

## Run the web demo

From the repository in Ubuntu, with Ghostscript available:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-test.txt
.venv/bin/python -m unittest discover -s tests -v
export INVOICE_DEMO_USERNAME=demo
read -rsp 'Demo password: ' INVOICE_DEMO_PASSWORD
echo
export INVOICE_DEMO_PASSWORD
.venv/bin/python -m uvicorn web_app:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000/ and sign in with username `demo` and the password you entered. Use printable ASCII credentials for browser HTTP Basic authentication.

- Under **Upload invoice**, choose a selectable-text PDF and click **Extract invoice**.
- Under **Try a sample**, select `demo-invoice.pdf` or `unseen-layout.pdf`.
- Open **Typed commands** to use `list demos`, `run demo 1`, `run demo 2`, or `extract my upload`.
- Use **Download JSON** or **Download PDF report** after extraction. Both use the displayed result. The PDF includes the source filename and renders non-ASCII characters as JSON escape sequences.

The API accepts one PDF up to 5 MiB in the multipart field `file`. Extraction has a 10-second timeout.

```sh
curl --fail-with-body -u demo -F 'file=@samples/demo-invoice.pdf;type=application/pdf' http://127.0.0.1:8000/api/extract
```

The Docker image installs Ghostscript and listens on `PORT` (default 8000). Set both credential variables in the hosting environment and serve the app over HTTPS.

Herdr pane exchange remains deferred and unverified.
