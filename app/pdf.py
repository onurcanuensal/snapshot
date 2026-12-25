from io import BytesIO

import segno
from fpdf import FPDF

from app import config

SCAN_HINTS = [
    "Mit der Handykamera scannen",
    "Scan with your phone camera",
    "Telefon kamerasıyla okutun",
    "Zeskanuj aparatem telefonu",
    "Scanați cu camera telefonului",
]


def new_pdf():
    pdf = FPDF(format="A4")
    pdf.set_auto_page_break(False)
    pdf.add_font("dejavu", "", config.APP_DIR / "fonts" / "DejaVuSans.ttf")
    pdf.add_page()
    return pdf


def block(pdf, text, size, gap=2, align="L"):
    pdf.set_font("dejavu", size=size)
    pdf.set_x(pdf.l_margin)
    pdf.multi_cell(pdf.epw, size * 0.5, text, align=align, new_x="LMARGIN", new_y="NEXT")
    pdf.ln(gap)


def qr_pdf(site_name, address, url):
    pdf = new_pdf()
    block(pdf, site_name, 28, 3, "C")
    block(pdf, address, 14, 0, "C")
    png = BytesIO()
    segno.make(url, error="q").save(png, kind="png", scale=12, border=4)
    png.seek(0)
    pdf.image(png, x=40, y=80, w=130, h=130)
    pdf.set_y(218)
    for hint in SCAN_HINTS:
        block(pdf, hint, 15, 1, "C")
    pdf.set_y(280)
    block(pdf, "Doneshot · Foto machen. Arbeit bewiesen.", 9, 0, "C")
    return bytes(pdf.output())
