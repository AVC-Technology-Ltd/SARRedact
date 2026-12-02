"""Builds a small fictional SAR bundle PDF, used by the tests, the self-test and for demos."""
import sys

from PySide6.QtCore import QMarginsF
from PySide6.QtGui import QFont, QGuiApplication, QPageSize, QPainter, QPdfWriter

PAGES = [
    [
        "From: Smith, John <john.smith@example.co.uk>",
        "To: Sarah Patel; HR Department",
        "Subject: Grievance - Mr J. Smith",
        "",
        "Dear Sarah,",
        "",
        "I met Mrs Okonkwo-Bell yesterday. John Smith said that Smith was unhappy.",
        "His address is 12 Oak Tree Road, Headingley, Leeds LS6 3AB.",
        "His mobile is 07700 900123 and the office line is +44 (0)113 496 0000.",
        "NI number AB 12 34 56 C, NHS no 943 476 5919, DOB: 14/03/1985.",
        "",
        "Kind regards,",
        "David O'Brien",
    ],
    [
        "Meeting notes - 3 March 2026",
        "Present: John Smith, Sarah Patel, Emma Clarke",
        "",
        "Emma Clarke explained the policy. Patel asked about pay.",
        "John said he would email sarah.patel@example.co.uk later.",
        "Sort code: 40-11-62, Account no 12345678.",
        "Car AB12 CDE was parked outside 4 Mill Lane, York YO1 7HH.",
        "Victoria Road is closed. Will you come on Monday?",
        "Smith thanked everyone.",
    ],
]


K = 1200 / 72  # points to drawing units


def build(path: str) -> str:
    app = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])  # noqa: F841 (fonts need it)
    w = QPdfWriter(path)
    w.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    w.setResolution(1200)  # fine glyph placement; drawing units are 1/1200 inch
    w.setPageMargins(QMarginsF(0, 0, 0, 0))
    p = QPainter(w)
    f = QFont("Arial")
    f.setPixelSize(11 * 1200 // 72)
    p.setFont(f)
    for n, lines in enumerate(PAGES):
        if n:
            w.newPage()
        for i, line in enumerate(lines):
            p.drawText(int(60 * K), int((80 + i * 18) * K), line)
    p.end()
    return path


if __name__ == "__main__":
    print(build(sys.argv[1] if len(sys.argv) > 1 else "sample_sar.pdf"))
