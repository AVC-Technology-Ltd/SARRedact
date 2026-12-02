"""PDF access through PDFium (pypdfium2): page sizes, text with character boxes, rendering.

All coordinates handed out are "page points": 1/72 inch, origin at the top left of the
page as it is displayed (rotation and crop box applied), y growing downwards.

PDFium is not thread-safe, so every call into it is made while holding LOCK.
"""
from __future__ import annotations

import ctypes
import threading
from dataclasses import dataclass, field

import pypdfium2 as pdfium
import pypdfium2.raw as raw

LOCK = threading.RLock()

Rect = tuple[float, float, float, float]  # x0, y0, x1, y1 in page points


@dataclass
class PageText:
    """The text of one page, one entry in `boxes` per character of `text`.

    Line breaks PDFium generates appear as "\\r\\n" and have no box (None).
    """
    text: str
    boxes: list[Rect | None] = field(default_factory=list)

    def rects(self, start: int, end: int, pad: float = 1.0) -> list[Rect]:
        """Boxes covering characters start..end, merged into one rectangle per line."""
        out: list[list[float]] = []
        for i in range(max(0, start), min(end, len(self.boxes))):
            b = self.boxes[i]
            if b is None or self.text[i].isspace():
                continue
            x0, y0, x1, y1 = b
            if out:
                r = out[-1]
                cy = (y0 + y1) / 2
                same_line = r[1] <= cy <= r[3] and x0 >= r[0] - 2
                if same_line:
                    r[0], r[1], r[2], r[3] = min(r[0], x0), min(r[1], y0), max(r[2], x1), max(r[3], y1)
                    continue
            out.append([x0, y0, x1, y1])
        return [(r[0] - pad, r[1] - pad, r[2] + pad, r[3] + pad) for r in out]

    def chars_in(self, rect: Rect) -> list[int]:
        """Indexes of the characters whose centre lies inside rect."""
        x0, y0, x1, y1 = rect
        hits = []
        for i, b in enumerate(self.boxes):
            if b is None:
                continue
            cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
            if x0 <= cx <= x1 and y0 <= cy <= y1:
                hits.append(i)
        return hits


class PdfFile:
    def __init__(self, path: str):
        self.path = path
        with LOCK:
            self.doc = pdfium.PdfDocument(path)
            self.sizes: list[tuple[float, float]] = [self.doc[i].get_size() for i in range(len(self.doc))]

    def __len__(self) -> int:
        return len(self.sizes)

    def close(self) -> None:
        with LOCK:
            self.doc.close()

    def render(self, index: int, scale: float):
        """The page as a PIL RGB image, `scale` pixels per point."""
        with LOCK:
            page = self.doc[index]
            bitmap = page.render(scale=scale, may_draw_forms=True)
            return bitmap.to_pil().convert("RGB")

    def text(self, index: int) -> PageText:
        with LOCK:
            page = self.doc[index]
            w, h = self.sizes[index]
            to_view = _page_transform(page, w, h)
            tp = page.get_textpage()
            n = tp.count_chars()
            chars, boxes, tight = [], [], []
            for i in range(n):
                code = raw.FPDFText_GetUnicode(tp, i)
                ch = chr(code) if code else "�"
                chars.append(ch)
                if raw.FPDFText_IsGenerated(tp, i) == 1 or ch in "\r\n":
                    boxes.append(None)
                    tight.append(None)
                    continue
                tl, _, tr, _ = tp.get_charbox(i, loose=False)
                tight.append((tl, tr))
                l, b, r, t = tp.get_charbox(i, loose=True)
                if r - l <= 0 or t - b <= 0:
                    boxes.append(None)
                    tight[-1] = None
                    continue
                xa, ya = to_view(l, t)
                xb, yb = to_view(r, b)
                boxes.append((min(xa, xb), min(ya, yb), max(xa, xb), max(ya, yb)))
            tp.close()
        return _drop_false_spaces(chars, boxes, tight)


def _drop_false_spaces(chars: list[str], boxes: list, tight: list) -> PageText:
    """PDFium adds a space wherever letters are spaced a little apart, which splits words
    from some PDF writers ("Okonkw o-Bell"). Drop added spaces where the gap is tiny."""
    out_c, out_b = [], []
    n = len(chars)
    for i, ch in enumerate(chars):
        if ch == " " and boxes[i] is None and 0 < i < n - 1:
            a, b = boxes[i - 1], boxes[i + 1]
            ta, tb = tight[i - 1], tight[i + 1]
            if a is not None and b is not None and ta and tb:
                h = min(a[3] - a[1], b[3] - b[1])
                same_line = abs((a[1] + a[3]) / 2 - (b[1] + b[3]) / 2) < h * 0.4
                # gap between the inked parts of the two letters, in unrotated PDF units
                gap = tb[0] - ta[1]
                if same_line and -h * 0.1 <= gap < h * 0.1 and chars[i - 1].isalnum() and chars[i + 1].isalnum():
                    continue
        out_c.append(ch)
        out_b.append(boxes[i])
    return PageText("".join(out_c), out_b)


def _page_transform(page, w: float, h: float):
    """Affine map from PDF user space to top-left page points, worked out with
    FPDF_PageToDevice on three points so rotation and crop box are honoured."""
    k = 64.0  # device integers lose precision, so map onto a larger device
    dx, dy = ctypes.c_int(), ctypes.c_int()

    def dev(x, y):
        raw.FPDF_PageToDevice(page.raw, 0, 0, int(w * k), int(h * k), 0, x, y, dx, dy)
        return dx.value / k, dy.value / k

    l, b, r, t = page.get_bbox()  # crop box in user space
    ox, oy = dev(l, b)
    ax, ay = dev(r, b)
    bx, by = dev(l, t)
    sx, sy = (r - l) or 1, (t - b) or 1
    m = ((ax - ox) / sx, (ay - oy) / sx, (bx - ox) / sy, (by - oy) / sy)

    def to_view(x, y):
        u, v = x - l, y - b
        return ox + m[0] * u + m[2] * v, oy + m[1] * u + m[3] * v

    return to_view


class Cancelled(Exception):
    """Raised inside a background job when the user presses Cancel."""
