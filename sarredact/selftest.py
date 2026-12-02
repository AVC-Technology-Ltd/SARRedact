"""End-to-end check of a build: make a sample PDF, find its personal data, export it.

Run with `SARRedact.exe --self-test [report.txt]` (or `python -m sarredact --self-test`).
Exit code 0 means every check passed.
"""
from __future__ import annotations

import sys
import tempfile
import traceback
from pathlib import Path


def run(report: str | None = None) -> int:
    lines: list[str] = []
    ok = True

    def check(name: str, cond: bool):
        nonlocal ok
        ok = ok and cond
        lines.append(f"{'PASS' if cond else 'FAIL'}  {name}")

    try:
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance() or QApplication(sys.argv[:1])  # noqa: F841 (fonts need it)
        import pypdfium2 as pdfium

        from sarredact import __version__, detect
        from sarredact.export import export, log_paths
        from sarredact.pdfdoc import PdfFile
        from sarredact.project import Project
        from sarredact.sample import build

        lines.append(f"SARRedact {__version__} self-test")
        with tempfile.TemporaryDirectory() as tmp:
            src = build(str(Path(tmp) / "sample.pdf"))
            pdf = PdfFile(src)
            texts = [pdf.text(i) for i in range(len(pdf))]
            check("PDF opened and text read", len(pdf) == 2 and "Smith" in texts[0].text)
            hits, labels = detect.find([t.text for t in texts], use_spacy=False)
            p = Project(pdf_path=src, pdf_size=Path(src).stat().st_size, page_sizes=list(pdf.sizes))
            p.apply_detection(hits, labels, texts)
            pdf.close()
            cats = {i.category for i in p.items}
            check("personal data found", {detect.NAME, detect.EMAIL, detect.PHONE, detect.ADDRESS} <= cats)
            key = next(i.entity for i in p.items if i.text == "J. Smith")
            p.set_entity(key, False)
            check("keeping one mention keeps the others", len(p.entity_items(key)) >= 6
                  and not any(i.redact for i in p.entity_items(key)))
            out = Path(tmp) / "sample_redacted.pdf"
            export(p, str(out), dpi=100, reviewed=True)
            doc = pdfium.PdfDocument(str(out))
            flat = all(doc[i].get_textpage().get_text_range().strip() == "" for i in range(len(doc)))
            check("export written with no text layer", len(doc) == 2 and flat)
            doc.close()
            check("redaction log written", all(x.exists() for x in log_paths(out)))
    except Exception:
        ok = False
        lines.append("FAIL  exception:\n" + traceback.format_exc())
    lines.append("RESULT: " + ("OK" if ok else "FAILED"))
    text = "\n".join(lines) + "\n"
    if report:
        Path(report).write_text(text, encoding="utf-8")
    else:
        print(text)
    return 0 if ok else 1
