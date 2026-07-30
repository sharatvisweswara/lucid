"""Exercise the Docker runtime's Docling PDF path with a text-native PDF."""

from pathlib import Path
from tempfile import TemporaryDirectory

from hermione.ingest.normalize import normalize


def _text_pdf(text: str) -> bytes:
    """Return a tiny valid one-page PDF containing ``text``."""
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        (
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>"
        ),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    stream = f"BT /F1 18 Tf 72 720 Td ({text}) Tj ET".encode()
    objects.append(
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream"
    )

    pdf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for number, obj in enumerate(objects, start=1):
        offsets.append(len(pdf))
        pdf.extend(f"{number} 0 obj\n".encode())
        pdf.extend(obj)
        pdf.extend(b"\nendobj\n")
    xref_offset = len(pdf)
    pdf.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode())
    pdf.extend(b"".join(f"{offset:010d} 00000 n \n".encode() for offset in offsets[1:]))
    pdf.extend(
        (
            f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
            f"startxref\n{xref_offset}\n%%EOF\n"
        ).encode()
    )
    return bytes(pdf)


def main() -> None:
    marker = "Hermione PDF runtime check"
    with TemporaryDirectory() as directory:
        pdf_path = Path(directory) / "runtime-check.pdf"
        pdf_path.write_bytes(_text_pdf(marker))
        result = normalize(pdf_path.read_bytes(), "application/pdf")
    if marker not in result.markdown:
        raise RuntimeError(f"Docling did not extract the PDF marker: {result.markdown!r}")
    print("Docling PDF runtime check passed")


if __name__ == "__main__":
    main()
