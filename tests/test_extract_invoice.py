import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "extract_invoice.py"


def generate_pdf(path: Path, number: str, total: str, currency: str | None) -> None:
    rows = [
        "Vendor: Cedar Office Supply",
        f"Invoice Number: {number}",
        "Invoice Date: 2026-12-08",
        f"Currency: {currency}" if currency else "",
        f"Total Amount Due: {total}",
    ]
    positioned = [(72, 720 - index * 20, row) for index, row in enumerate(rows) if row]
    write_pdf(path, positioned)


def write_pdf(path, positioned):
    postscript = ["%!PS", "/Helvetica findfont 12 scalefont setfont"]
    for x, y, content in positioned:
        postscript.append(f"{x} {y} moveto ({content}) show")
    postscript.append("showpage")
    subprocess.run(
        [
            "gs", "-q", "-dSAFER", "-dBATCH", "-dNOPAUSE",
            "-sDEVICE=pdfwrite", f"-sOutputFile={path}", "-",
        ],
        input="\n".join(postscript),
        text=True,
        capture_output=True,
        check=True,
    )


class InvoiceCliTest(unittest.TestCase):
    def assert_invoice_vendor(self, pdf, expected):
        subprocess.run([sys.executable, str(CLI), str(pdf)], cwd=pdf.parent, check=True)
        output = pdf.parent / "output" / pdf.with_suffix(".json").name
        actual = json.loads(output.read_text())
        self.assertEqual(actual["vendor_name"], expected)

    def assert_processor_footer_vendor(self, expected, seller_row=None):
        with TemporaryDirectory() as directory:
            pdf = Path(directory) / "processor-footer.pdf"
            rows = [
                (72, 750, "INVOICE"),
                (72, 720, "Bill To: Blue Meadow Library"),
                (72, 460, "Amount Due: GBP 210.00"),
                (72, 440, "Payments handled by Example Processing Ltd"),
                (72, 105, "Thank you for your business."),
                (72, 85, "Example Processing Ltd"),
                (72, 65, "27 West Quay, Bristol"),
            ]
            if seller_row:
                rows.insert(1, (72, 735, seller_row))
            write_pdf(pdf, rows)
            self.assert_invoice_vendor(pdf, expected)

    def test_processor_footer_without_seller(self):
        self.assert_processor_footer_vendor(None)

    def test_processor_footer_with_explicit_seller(self):
        self.assert_processor_footer_vendor(
            "Harbor Lantern Studio Ltd", "Seller: Harbor Lantern Studio Ltd"
        )

    def test_processor_footer_with_seller_heading(self):
        self.assert_processor_footer_vendor(
            "Harbor Lantern Studio Ltd", "Harbor Lantern Studio Ltd"
        )

    def assert_harbor_lantern_with_footer_line(self, line):
        sample = ROOT / "samples/unseen-layout.pdf"
        with TemporaryDirectory() as directory:
            pdf = Path(directory) / "harbor-lantern.pdf"
            add_footer_line = (
                "<< /EndPage { exch pop 2 ne { "
                "/Helvetica findfont 10 scalefont setfont "
                f"68 40 moveto ({line}) show true "
                "} { false } ifelse } >> setpagedevice"
            )
            subprocess.run(
                [
                    "gs", "-q", "-dSAFER", "-dBATCH", "-dNOPAUSE",
                    "-sDEVICE=pdfwrite", f"-sOutputFile={pdf}",
                    "-c", add_footer_line, "-f", str(sample),
                ],
                capture_output=True,
                check=True,
            )
            self.assert_invoice_vendor(pdf, "Harbor Lantern Studio Ltd")

    def test_seller_signoff_followed_by_phone(self):
        self.assert_harbor_lantern_with_footer_line("Tel: +44 117 555 0100")

    def test_seller_signoff_followed_by_page_number(self):
        self.assert_harbor_lantern_with_footer_line("Page 1 of 1")

    def test_seller_identified_in_invoice_signoff(self):
        sample = ROOT / "samples/unseen-layout.pdf"
        expected = json.loads(sample.with_suffix(".expected.json").read_text())
        with TemporaryDirectory() as directory:
            workspace = Path(directory)
            subprocess.run([sys.executable, str(CLI), str(sample)], cwd=workspace, check=True)
            actual = json.loads((workspace / "output/unseen-layout.json").read_text())
            self.assertEqual(actual, expected)

    def test_unattributed_footer_company_is_not_a_seller(self):
        with TemporaryDirectory() as directory:
            workspace = Path(directory)
            pdf = workspace / "unattributed-footer.pdf"
            write_pdf(pdf, [
                (72, 750, "INVOICE"),
                (72, 720, "Bill To: Blue Meadow Library"),
                (72, 460, "Amount Due: GBP 210.00"),
                (72, 85, "Example Processing Ltd"),
                (72, 65, "27 West Quay, Bristol"),
            ])
            subprocess.run([sys.executable, str(CLI), str(pdf)], cwd=workspace, check=True)
            actual = json.loads((workspace / "output/unattributed-footer.json").read_text())
            self.assertIsNone(actual["vendor_name"])

    def test_balance_due_and_conflicting_invoice_numbers(self):
        with TemporaryDirectory() as directory:
            workspace = Path(directory)
            pdf = workspace / "balance.pdf"
            rows = [
                "Alpine Stationery Inc.",
                "Invoice No. AS-100",
                "Invoice No. AS-101",
                "Invoice Date: 03/04/2026",
                "Due Date: 03/25/2026",
                "Currency: CAD",
                "Grand Total: $150.00",
                "Amount Due: $150.00",
                "Balance Due: $100.00",
            ]
            write_pdf(pdf, [(72, 720 - index * 20, row) for index, row in enumerate(rows)])
            subprocess.run([sys.executable, str(CLI), str(pdf)], cwd=workspace, check=True)
            data = json.loads((workspace / "output/balance.json").read_text())
            self.assertEqual(data, {
                "vendor_name": "Alpine Stationery Inc.",
                "invoice_number": None,
                "invoice_date": "2026-03-04",
                "currency": "CAD",
                "total_amount_due": "100.00",
            })

    def test_demo_regression_and_two_column_invoice(self):
        with TemporaryDirectory() as directory:
            workspace = Path(directory)
            columns = workspace / "columns.pdf"
            rows = [
                ("Supplier", "Northwind Paper Ltd"),
                ("Invoice #", "NP-417"),
                ("Issue Date", "03/04/2026"),
                ("Subtotal", "$125.00"),
                ("Amount Due", "$151.25"),
            ]
            # Write each visual column separately in the PDF content stream.
            write_pdf(columns, [
                (x, 720 - index * 20, row[column])
                for column, x in enumerate((72, 320))
                for index, row in enumerate(rows)
            ])
            cases = {
                ROOT / "samples/demo-invoice.pdf": {
                    "vendor_name": "Cedar Office Supply",
                    "invoice_number": "INV-001",
                    "invoice_date": "2026-12-08",
                    "currency": "USD",
                    "total_amount_due": "125.50",
                },
                columns: {
                    "vendor_name": "Northwind Paper Ltd",
                    "invoice_number": "NP-417",
                    "invoice_date": "2026-04-03",
                    "currency": "USD",
                    "total_amount_due": "151.25",
                },
            }
            for pdf, expected in cases.items():
                with self.subTest(pdf=pdf.name):
                    subprocess.run([sys.executable, str(CLI), str(pdf)], cwd=workspace, check=True)
                    output = workspace / "output" / pdf.with_suffix(".json").name
                    self.assertEqual(json.loads(output.read_text()), expected)

    def test_two_invoices_and_replacement(self):
        with TemporaryDirectory() as directory:
            workspace = Path(directory)
            output = workspace / "output"
            first = workspace / "invoice-a.pdf"
            second = workspace / "invoice-b.pdf"
            generate_pdf(first, "INV-001", "125.50", "USD")
            generate_pdf(second, "INV-002", "1,250.75", None)

            expected = {
                "invoice-a.json": {
                    "vendor_name": "Cedar Office Supply",
                    "invoice_number": "INV-001",
                    "invoice_date": "2026-12-08",
                    "currency": "USD",
                    "total_amount_due": "125.50",
                },
                "invoice-b.json": {
                    "vendor_name": "Cedar Office Supply",
                    "invoice_number": "INV-002",
                    "invoice_date": "2026-12-08",
                    "currency": None,
                    "total_amount_due": "1250.75",
                },
            }

            for pdf in (first, second):
                subprocess.run([sys.executable, str(CLI), str(pdf)], cwd=workspace, check=True)

            self.assertEqual(
                {path.name: json.loads(path.read_text()) for path in output.iterdir()},
                expected,
            )

            first_output = output / "invoice-a.json"
            first_output.write_text("{}")
            subprocess.run([sys.executable, str(CLI), str(first)], cwd=workspace, check=True)
            self.assertEqual(json.loads(first_output.read_text()), expected[first_output.name])


if __name__ == "__main__":
    unittest.main()
