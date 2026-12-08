"""Extract fields from selectable-text English invoices."""

import argparse
import json
from pathlib import Path
import subprocess
from tempfile import NamedTemporaryFile


from invoice_fields import identify_fields


def extract_invoice(pdf: Path, *, require_text: bool = False) -> dict[str, str | None]:
    """Read the text layer and identify the five invoice fields."""
    with pdf.open("rb") as source:
        if source.read(5) != b"%PDF-":
            raise ValueError(f"Input is not a PDF: {pdf}")

    result = subprocess.run(
        [
            "gs", "-q", "-dSAFER", "-dBATCH", "-dNOPAUSE", "-dPDFSTOPONERROR",
            "-sDEVICE=txtwrite", "-sOutputFile=-", "-f", str(pdf.resolve()),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )

    if require_text and not result.stdout.strip():
        raise ValueError("The PDF has no selectable text.")

    return identify_fields(result.stdout)


def save_invoice(pdf: Path, invoice: dict[str, str | None]) -> Path:
    """Replace the output only once the new JSON has been written."""
    destination = Path("output") / pdf.with_suffix(".json").name
    destination.parent.mkdir(exist_ok=True)

    temporary = NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=destination.parent, delete=False
    )
    temporary_path = Path(temporary.name)
    try:
        with temporary:
            json.dump(invoice, temporary, ensure_ascii=False, indent=2)
            temporary.write("\n")
        temporary_path.replace(destination)
    finally:
        temporary_path.unlink(missing_ok=True)

    return destination


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path, help="path to one invoice PDF")
    parser.add_argument("--require-text", action="store_true", help="reject PDFs without selectable text")
    args = parser.parse_args()

    if not args.pdf.is_file():
        parser.exit(1, f"Error: input file not found: {args.pdf}\n")

    try:
        invoice = extract_invoice(args.pdf, require_text=args.require_text)
        destination = save_invoice(args.pdf, invoice)
    except subprocess.CalledProcessError as error:
        detail = error.stderr.strip() or "Ghostscript could not read the PDF"
        parser.exit(1, f"Error: {detail}\n")
    except (OSError, ValueError) as error:
        parser.exit(1, f"Error: {error}\n")

    print(destination)


if __name__ == "__main__":
    main()
