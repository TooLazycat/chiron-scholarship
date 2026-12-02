"""Write the deterministic, two-page Korean development form used for the PDF comparison."""

import sys
from pathlib import Path

from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfgen import canvas


def write(path):
    font = "HYSMyeongJo-Medium"
    pdfmetrics.registerFont(UnicodeCIDFont(font))
    pdf = canvas.Canvas(str(path), pagesize=(420, 580), invariant=1, pageCompression=0)
    pdf.setAuthor("PROJECT CHIRON")
    pdf.setTitle("Korean scholarship form / synthetic development fixture")
    for title, track, requirement, note in (
        ("장학 유형", "가형", "재학생", "각주 가형은 별도 심사"),
        ("계속 표", "나형", "휴학생", "각주 나형은 별도 서류 필요"),
    ):
        pdf.setFont(font, 12)
        pdf.drawString(40, 530, title)
        for y in (365, 395, 425):
            pdf.line(40, y, 350, y)
        for x in (40, 160, 350):
            pdf.line(x, 365, x, 425)
        for x, y, value in (
            (50, 405, "유형"),
            (170, 405, "학적"),
            (50, 375, track),
            (170, 375, requirement),
        ):
            pdf.drawString(x, y, value)
        pdf.drawString(40, 90, note)
        pdf.showPage()
    pdf.save()


if __name__ == "__main__":
    write(Path(sys.argv[1]))
