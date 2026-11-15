"""Deterministic, public-domain synthetic acceptance content; no model stubs."""

NOTE = (
    "M4 acceptance expedition log. The copper kestrel observatory stores its "
    "emergency telescope key in the violet cabinet. The cabinet code is 7319. "
    "This synthetic note is the authoritative key storage record. A custodian "
    "records each inspection in the observatory register and verifies the key "
    "before closing the violet cabinet. This record contains no private data."
)
HTML = b"""<!doctype html><html><head><title>Copper kestrel field schedule</title></head>
<body><article><h1>Copper kestrel field schedule</h1>
<p>The copper kestrel observatory conducts its weekly telescope inspection on
Tuesday at 09:30. The inspection checks the lens, mount, and emergency key.</p>
<p>The violet cabinet holds the emergency telescope key. A custodian signs the
inspection register after checking the cabinet and the telescope mount.</p>
<p>This field schedule is a synthetic acceptance fixture, served by a disposable
local HTTP server. It contains no live source material or private library data.</p>
</article></body></html>"""
PDF_LINES = [
    "Copper kestrel observatory safety bulletin",
    "The emergency telescope key is stored in the violet cabinet.",
    "The cabinet code is 7319. Inspect the telescope every Tuesday.",
    "This small text-native PDF is a synthetic acceptance fixture.",
    "The custodian checks the cabinet after each weekly inspection.",
    "The register records telescope maintenance and emergency access.",
]


def text_pdf():
    """One-page PDF with deterministic bytes, xref and a standard built-in font."""
    lines = []
    for i, line in enumerate(PDF_LINES):
        escaped = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        lines.append(f"{'0 -24 Td ' if i else ''}({escaped}) Tj")
    stream = ("BT /F1 12 Tf 48 740 Td " + " ".join(lines) + " ET").encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        f"<< /Length {len(stream)} >>\nstream\n".encode() + stream + b"\nendstream",
    ]
    pdf = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, obj in enumerate(objects, 1):
        offsets.append(len(pdf))
        pdf.extend(f"{i} 0 obj\n".encode() + obj + b"\nendobj\n")
    xref = len(pdf)
    pdf.extend(b"xref\n0 6\n0000000000 65535 f \n")
    for offset in offsets:
        pdf.extend(f"{offset:010d} 00000 n \n".encode())
    pdf.extend(f"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return bytes(pdf)
