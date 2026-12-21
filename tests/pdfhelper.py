"""Minimale PDF-Erzeugung für Tests (Helvetica-Text je Seite, ohne Fremdbibliothek)."""


def _esc(s: str) -> str:
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def pdf_mit_text(seiten: list[list[str]]) -> bytes:
    """seiten = Liste von Seiten, jede Seite = Liste von Textzeilen. Leere Zeilenliste = Seite ohne Text (wie Scan)."""
    objs: list[bytes] = []
    n = len(seiten)
    kids = " ".join(f"{3 + 2 * i} 0 R" for i in range(n))
    objs.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    objs.append(f"<< /Type /Pages /Kids [{kids}] /Count {n} >>".encode())
    font_nr = 3 + 2 * n
    for i, zeilen in enumerate(seiten):
        objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents {4 + 2 * i} 0 R "
                    f"/Resources << /Font << /F1 {font_nr} 0 R >> >> >>".encode())
        if zeilen:
            ops = ["BT", "/F1 11 Tf", "14 TL", "50 780 Td"]
            for z in zeilen:
                ops.append(f"({_esc(z)}) Tj T*")
            ops.append("ET")
        else:
            ops = ["0.5 g", "50 50 400 300 re", "f"]       # nur eine Fläche, kein Text
        body = "\n".join(ops).encode("latin-1", "replace")
        objs.append(b"<< /Length " + str(len(body)).encode() + b" >>\nstream\n" + body + b"\nendstream")
    objs.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    out = bytearray(b"%PDF-1.4\n")
    offs = []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += f"{i} 0 obj\n".encode() + o + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n".encode() + b"0000000000 65535 f \n"
    for o in offs:
        out += f"{o:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)
