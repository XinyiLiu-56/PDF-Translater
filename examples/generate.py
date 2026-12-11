"""Generate a two-page demo document using only PyMuPDF."""

from pathlib import Path

import pymupdf as pdf


NAVY = (0.08, 0.17, 0.28)
BLUE = (0.10, 0.36, 0.57)


def add_heading(page, title, paragraph):
    page.insert_text((36, 45), title, fontname="hebo", fontsize=24, color=NAVY)
    page.draw_line((36, 57), (564, 57), color=BLUE, width=1.1)
    page.insert_textbox(pdf.Rect(36, 74, 564, 142), paragraph, fontsize=14, color=NAVY)


def generate(path: Path) -> None:
    with pdf.open() as image, pdf.open() as doc:
        page = doc.new_page(width=600, height=360)
        add_heading(page, "A simple electric circuit",
                    "A battery supplies energy to a lamp. Current flows when the switch is closed.")
        page.insert_text((36, 175), "The circuit must form a closed loop.", fontsize=14, color=NAVY)
        page.insert_text((36, 219), "V = I x R", fontname="cour", fontsize=18, color=BLUE)

        diagram = image.new_page(width=528, height=178)
        for x, label in ((16, "Solar panel"), (195, "Battery"), (376, "Lamp")):
            diagram.draw_rect(pdf.Rect(x, 28, x + 132, 96), color=BLUE, fill=(0.91, 0.95, 0.98), width=1.4)
            diagram.insert_text((x + 12, 68), label, fontsize=16, color=NAVY)
        for x in (152, 331):
            diagram.draw_line((x, 62), (x + 36, 62), color=BLUE, width=2)
            diagram.draw_polyline([(x + 29, 55), (x + 36, 62), (x + 29, 69)], color=BLUE, width=2)
        page = doc.new_page(width=600, height=360)
        add_heading(page, "How solar panels power a lamp",
                    "The diagram shows how stored energy can power a lamp.")
        page.insert_image(pdf.Rect(36, 138, 564, 316), pixmap=diagram.get_pixmap(dpi=180))
        doc.save(path, deflate=True)


if __name__ == "__main__":
    generate(Path(__file__).with_name("sample-input.pdf"))
