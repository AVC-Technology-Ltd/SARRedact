"""Write the redacted PDF and its redaction log.

Every page is rendered to an image, the redactions are painted on as solid black boxes and
the image becomes the new page. Nothing of the original page survives (text, hidden layers,
annotations, metadata, attachments), so redacted text cannot be copied or recovered. The
output is not searchable.
"""
from __future__ import annotations

import hashlib
import io
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import pypdfium2 as pdfium
from PIL import ImageDraw

from sarredact import APP_NAME, __version__
from sarredact.pdfdoc import LOCK, Cancelled, PdfFile
from sarredact.project import Project


def sha256(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def log_paths(output) -> tuple[Path, Path]:
    stem = str(Path(output).with_suffix(""))
    return Path(f"{stem}.redaction-log.json"), Path(f"{stem}.redaction-log.txt")


def export(project: Project, output: str, *, dpi: int = 200, operator: str = "", reference: str = "",
           reviewed: bool = False, notes: str = "", progress=None, cancelled=None) -> dict:
    src = Path(project.pdf_path)
    out = Path(output)
    tmp = out.with_name(out.name + ".part")
    scale = dpi / 72.0
    source = PdfFile(str(src))
    try:
        with LOCK:
            dest = pdfium.PdfDocument.new()
        for index in range(project.page_count):
            if cancelled and cancelled():
                raise Cancelled()
            img = source.render(index, scale)
            draw = ImageDraw.Draw(img)
            for x0, y0, x1, y1 in project.redaction_rects(index):
                draw.rectangle([x0 * scale, y0 * scale, x1 * scale, y1 * scale], fill=(0, 0, 0))
            buf = io.BytesIO()
            img.save(buf, "JPEG", quality=88, dpi=(dpi, dpi))
            buf.seek(0)
            w, h = project.page_sizes[index]
            with LOCK:
                page = dest.new_page(w, h)
                obj = pdfium.PdfImage.new(dest)
                obj.load_jpeg(buf, inline=True)
                obj.set_matrix(pdfium.PdfMatrix().scale(w, h))
                page.insert_obj(obj)
                page.gen_content()
                page.close()
            if progress:
                progress(index + 1, project.page_count)
        with LOCK:
            dest.save(str(tmp))
            dest.close()
        tmp.replace(out)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    finally:
        source.close()

    redacted = [i for i in project.items if i.redact]
    kept = [i for i in project.items if not i.redact]
    log = {
        "tool": f"{APP_NAME} {__version__}",
        "created": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "operator": operator,
        "sar_reference": reference,
        "operator_confirmed_full_review": reviewed,
        "notes": notes,
        "source": {"file": str(src), "size_bytes": src.stat().st_size, "sha256": sha256(src),
                   "pages": project.page_count},
        "output": {"file": str(out), "size_bytes": out.stat().st_size, "sha256": sha256(out),
                   "method": f"pages flattened to images at {dpi} dpi, redactions burned in as solid black"},
        # categories and page numbers only: the log must not repeat the personal data it redacts
        "redacted_by_category": dict(Counter(i.category for i in redacted)),
        "kept_by_category": dict(Counter(i.category for i in kept)),
        "redactions_by_page": {str(p + 1): n for p, n in sorted(Counter(i.page for i in redacted).items())},
        "manual_redactions": sum(1 for i in redacted if i.source == "manual"),
    }
    json_path, txt_path = log_paths(out)
    json_path.write_text(json.dumps(log, indent=2), encoding="utf-8")
    txt_path.write_text(_text_log(log), encoding="utf-8")
    return log


def _text_log(log: dict) -> str:
    s, o = log["source"], log["output"]
    lines = [
        f"{APP_NAME} redaction log",
        "=" * 40,
        f"Created:            {log['created']}",
        f"Tool:               {log['tool']}",
        f"Operator:           {log['operator'] or '(not given)'}",
        f"SAR reference:      {log['sar_reference'] or '(not given)'}",
        f"Full review confirmed by operator: {'YES' if log['operator_confirmed_full_review'] else 'NO'}",
        "",
        "Original document:",
        f"  File:     {s['file']}",
        f"  Pages:    {s['pages']}",
        f"  SHA-256:  {s['sha256']}",
        "",
        "Redacted copy:",
        f"  File:     {o['file']}",
        f"  SHA-256:  {o['sha256']}",
        f"  Method:   {o['method']}",
        "",
        f"Redacted ({sum(log['redacted_by_category'].values())}):",
    ]
    lines += [f"  {k:<16} {v}" for k, v in sorted(log["redacted_by_category"].items())] or ["  none"]
    lines += ["", f"Left visible ({sum(log['kept_by_category'].values())}):"]
    lines += [f"  {k:<16} {v}" for k, v in sorted(log["kept_by_category"].items())] or ["  none"]
    lines += ["", "Redactions per page:"]
    lines += [f"  page {k:<5} {v}" for k, v in log["redactions_by_page"].items()] or ["  none"]
    lines += [f"", f"Added by hand: {log['manual_redactions']}"]
    if log["notes"]:
        lines += ["", "Notes:", log["notes"]]
    lines += ["", "The log lists categories and counts only, not the redacted data itself.",
              "The person releasing this document is responsible for checking every page before disclosure."]
    return "\n".join(lines) + "\n"
