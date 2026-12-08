"""Render a small, selectable-text PDF using a standard PDF font."""

import json
import textwrap


def make_pdf_report(filename: str, fields: dict[str, str | None]) -> bytes:
    lines = ["Invoice extraction report", ""]
    for key, value in (("Source filename", filename), *fields.items()):
        # JSON notation preserves nulls and escapes characters outside ASCII.
        display = json.dumps(value, ensure_ascii=True)
        lines.extend(textwrap.wrap(
            f"{key}: {display}", width=80, subsequent_indent="  ", break_on_hyphens=False,
        ))

    pages = [lines[start:start + 44] for start in range(0, len(lines), 44)]
    kids = " ".join(f"{4 + index * 2} 0 R" for index in range(len(pages)))
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>".encode("ascii"),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>",
    ]
    for index, page in enumerate(pages):
        stream = ["BT /F1 10 Tf 54 738 Td 15 TL"]
        for line in page:
            literal = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            stream.append(f"({literal}) Tj T*")
        stream.append("ET")
        data = ("\n".join(stream) + "\n").encode("ascii")
        objects.extend([
            (f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
             f"/Resources << /Font << /F1 3 0 R >> >> /Contents {5 + index * 2} 0 R >>").encode("ascii"),
            f"<< /Length {len(data)} >>\nstream\n".encode("ascii") + data + b"endstream",
        ])

    pdf = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, obj in enumerate(objects, start=1):
        offsets.append(len(pdf))
        pdf.extend(f"{number} 0 obj\n".encode("ascii") + obj + b"\nendobj\n")
    xref = len(pdf)
    size = len(objects) + 1
    pdf.extend(f"xref\n0 {size}\n0000000000 65535 f \n".encode("ascii"))
    for offset in offsets:
        pdf.extend(f"{offset:010d} 00000 n \n".encode("ascii"))
    pdf.extend(f"trailer\n<< /Size {size} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode("ascii"))
    return bytes(pdf)
