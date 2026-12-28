"""Buyer-facing single-page quotation. Only explicit display fields are used."""

from decimal import Decimal
from io import BytesIO

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen.canvas import Canvas


def pdf(sheet):
    out = BytesIO()
    c = Canvas(out, pagesize=A4)
    title = f"VL-{sheet['id']:05d}"
    c.setTitle("VERALOOM | " + title)
    c.setAuthor("CrossBorder Copilot")
    ink, green, muted = "#152F30", "#08665F", "#576D70"

    def text(x, y, value, size=11, color=ink, bold=False, right=False):
        font = "Helvetica-Bold" if bold else "Helvetica"
        c.setFillColor(color)
        c.setFont(font, size)
        (c.drawRightString if right else c.drawString)(x, 842 - y, str(value))

    def box(x, y, w, h, color):
        c.setFillColor(color)
        c.rect(x, 842 - y - h, w, h, fill=1, stroke=0)

    def usd(value):
        return f"{Decimal(str(value)):,.2f}"

    box(0, 0, 596, 9, green)
    text(44, 64, "VERALOOM", 18, green, True)
    text(551, 63, "DEMO    /    NOT A BINDING OFFER", 9, muted, True, True)
    text(44, 141, "Quotation", 33, ink, True)
    text(551, 139, title, 15, ink, True, True)
    for x, label, val in [
        (44, "ISSUE DATE", sheet["created"]),
        (224, "VALID THROUGH", sheet["expiry"]),
        (416, "CURRENCY", "USD"),
    ]:
        text(x, 187, label, 9, muted, True)
        text(x, 207, val, 12)
    box(44, 250, 507, 35, green)
    for x, label in [
        (55, "ITEM"),
        (322, "UNITS"),
        (410, "UNIT PRICE"),
        (539, "AMOUNT"),
    ]:
        text(x, 272, label, 9, "#FFFFFF", True, x != 55)
    p = sheet["product"]
    text(55, 313, f"{p['color'].title()} {p['material']} rug", 12, ink, True)
    text(55, 333, p["sku"] + "   /   " + p["dimensions"].replace("×", "x"), 10, muted)
    text(322, 313, f"{sheet['quantity']:,}", 10, ink, False, True)
    unit, total = usd(sheet["unit_price"]), usd(sheet["total_price"])
    text(410, 313, unit, 8 if len(unit) > 13 else 9, ink, False, True)
    text(539, 313, total, 7 if len(total) > 22 else 9, ink, False, True)
    box(44, 365, 507, 55, "#E7F3EF")
    text(56, 398, "TOTAL   /   USD", 11, green, True)
    text(539, 399, usd(sheet["total_price"]), 18, green, True, True)
    text(44, 492, "Commercial notes", 15, ink, True)
    shipping = sheet.get("shipping")
    if shipping:
        notes = [
            shipping["title"] + "   /   Simulated freight quotation",
            {
                "CIF": "Ocean freight and cargo insurance included to the named port.",
                "FOB": "Main carriage and cargo insurance excluded. Buyer arranges freight.",
                "AIR": "Air freight included to the named airport. Insurance excluded.",
            }[shipping["mode"]],
            "Import duties, taxes, destination handling and final delivery excluded.",
            "Indicative production: "
            + str(sheet["factory"]["days"])
            + " days."
            + (
                " Transit arranged by buyer."
                if shipping["mode"] == "FOB"
                else " Estimated transit: " + str(shipping["days"]) + " days."
            ),
            "Schedule and trade terms require written confirmation.",
        ]
    else:
        notes = [
            "Prices are indicative and apply to the quantity and specifications above.",
            "Freight, insurance, taxes and duties are excluded.",
            "Production schedule and delivery date require written confirmation.",
            "Please confirm the delivery destination and requested trade terms.",
        ]
    for i, line in enumerate(notes):
        text(46, 527 + i * 25, line, 10, muted)
    box(44, 753, 507, 1, "#D7E4E1")
    text(
        44, 778, "FICTIONAL PRODUCT DATA    /    FOR DEMONSTRATION ONLY", 8, muted, True
    )
    text(551, 778, "1  /  1", 9, muted, False, True)
    c.save()
    return out.getvalue()
