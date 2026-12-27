"""The made-up article the tests read (tests/live/site/article.pdf): python tools/make_test_pdf.py"""
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PyQt6.QtCore import QMarginsF, QRectF  # noqa: E402
from PyQt6.QtGui import QFont, QGuiApplication, QPageLayout, QPageSize, QPainter, QPdfWriter  # noqa: E402

PAGES = [["Sharing Data and the Pace of Research", "Jane Doe and Ravi Rao", "Journal of Made-Up Studies 2 (3), 90-92. https://doi.org/10.1000/example.308",
          "Sharing the data behind a paper is asso-\nciated with more citations. We looked at\neighty-five trials, and found the well-\nknown effect again. It was not small."],
         ["The effect held for every year we looked at.", "Laboratories that shared early were cited\nmore often than those that shared late, and\nthe difference grew with time."],
         ["References", "Roe, A. (2001). An associated work. https://doi.org/10.1000/other.999"]]

app = QGuiApplication(sys.argv)
out = Path(__file__).parent.parent / "tests" / "live" / "site" / "article.pdf"
writer = QPdfWriter(str(out))
writer.setTitle("Microsoft Word - final_v3.docx")
writer.setResolution(100)
writer.setPageLayout(QPageLayout(QPageSize(QPageSize.PageSizeId.A5), QPageLayout.Orientation.Portrait, QMarginsF(12, 12, 12, 12)))
painter = QPainter(writer)
painter.setFont(QFont("Helvetica", 10))
for at, page in enumerate(PAGES):
    if at:
        writer.newPage()
    y = 0
    for text in page:
        y += painter.drawText(QRectF(0, y, 480, 600), 0, text).height() + 24
painter.end()
