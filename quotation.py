"""Buyer-facing single-page quotation. Only explicit display fields are used."""

from decimal import Decimal
from io import BytesIO

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen.canvas import Canvas


def pdf(sheet):
    if "lines" in sheet:
        return batch_pdf(sheet)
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


def batch_pdf(sheet):
    out = BytesIO()
    c = Canvas(out, pagesize=A4)
    title = f"VT-{sheet['id']:05d}"
    c.setTitle("VERALOOM | " + title)
    c.setAuthor("CrossBorder Copilot")
    green, ink, muted = "#09695D", "#153337", "#566E71"

    def text(x, y, label, size=10, color=ink, bold=False, right=False, width=240):
        font = "Helvetica-Bold" if bold else "Helvetica"
        size = min(size, size * width / max(1, c.stringWidth(label, font, size)))
        c.setFillColor(color)
        c.setFont(font, size)
        (c.drawRightString if right else c.drawString)(x, 842 - y, label)

    def box(y, h, color):
        c.setFillColor(color)
        c.rect(40, 842 - y - h, 515, h, stroke=0, fill=1)

    def usd(value):
        return f"{Decimal(str(value)):,.2f}"

    box(35, 3, green)
    text(40, 71, "VERALOOM", 18, green, True)
    text(555, 70, "DEMO   /   NON-BINDING", 9, muted, True, True)
    text(40, 121, "Quotation", 30, ink, True)
    text(555, 117, title, 14, ink, True, True)
    for x, key, val in [
        (40, "ISSUED", sheet["created"]),
        (218, "VALID THROUGH", sheet["expiry"]),
        (
            389,
            "BASIS   /   USD",
            sheet["shipping"]["title"] if sheet["shipping"] else "Goods only",
        ),
    ]:
        text(x, 156, key, 9, muted, True)
        text(x, 174, val, 11)
    box(198, 30, green)
    for x, label in [
        (51, "ITEM   /   SPECIFICATION"),
        (306, "UNITS"),
        (411, "UNIT PRICE"),
        (544, "AMOUNT"),
    ]:
        text(x, 217, label, 9, "#FFFFFF", True, x != 51)
    y = 228
    for i, l in enumerate(sheet["lines"]):
        p = l["product"]
        if i % 2:
            box(y, 46, "#F4F8F7")
        text(51, y + 18, f"{p['color'].title()} {p['material']} rug", 10, ink, True)
        text(
            51,
            y + 33,
            p["sku"] + "   /   " + p["dimensions"].replace("×", "x"),
            9,
            muted,
            width=182,
        )
        for x, val, width in [
            (306, f"{l['quantity']:,}", 66),
            (411, usd(l["unit_price"]), 95),
            (544, usd(l["total_price"]), 123),
        ]:
            text(x, y + 26, val, 10, ink, False, True, width)
        y += 46
    box(y, 46, "#DCF2EC")
    text(51, y + 28, "TOTAL   /   USD", 10, green, True)
    text(306, y + 28, f"{sheet['quantity']:,}", 10, green, True, True, 70)
    text(544, y + 29, usd(sheet["total_price"]), 16, green, True, True, 220)
    notes = {
        None: "Freight and insurance excluded.",
        "CIF": "Includes ocean freight and insurance to the indicated port.",
        "FOB": "Main carriage and cargo insurance excluded. Buyer arranges freight.",
        "AIR": "Includes air freight to the indicated airport.",
    }
    text(40, y + 80, "Commercial notes", 12, ink, True)
    text(
        40,
        y + 100,
        notes[sheet["shipping"]["mode"] if sheet["shipping"] else None],
        10,
        muted,
        width=510,
    )
    text(
        40,
        y + 117,
        "Duties, taxes, destination handling and final delivery excluded. Confirm timing in writing.",
        10,
        muted,
        width=510,
    )
    box(763, 1, "#D1DFDB")
    text(40, 786, "FICTIONAL DATA   /   FOR DEMONSTRATION ONLY", 8, muted, True)
    text(555, 786, "1   /   1", 9, muted, False, True)
    c.save()
    return out.getvalue()
