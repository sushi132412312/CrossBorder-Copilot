"""Deterministic supplier eligibility, price breaks and customer-safe copy."""

import json
from decimal import ROUND_HALF_UP, Decimal

from copilot import COLORS, MATERIALS, ROOT, calculate_quote, margin_rate, positive

SUPPLIERS = json.loads((ROOT / "data/suppliers.json").read_text(encoding="utf8"))
IDS = {s["id"] for s in SUPPLIERS}


def product_view(row):
    size = row["size"]
    return {
        **row,
        "label": COLORS[row["color"]] + MATERIALS[row["material"]] + "地毯",
        "dimensions": f"{size['width_cm']} × {size['length_cm']} cm",
    }


def offer(p, factory, qty, deadline):
    n = positive(qty)
    band = 2 if n >= 1000 else 1 if n >= 500 else 0
    moq = max(p["moq"], factory["min"])
    discount = Decimal(factory["discounts"][band])
    cost = None
    reasons = []
    if n < moq:
        reasons.append(f"还差 {moq - n} 张")
    if deadline and factory["days"] > deadline:
        reasons.append(f"超期 {factory['days'] - deadline} 天")
    if p["unit_cost"] is None:
        reasons.append("成本待核")
    else:
        cost = (
            Decimal(str(p["unit_cost"])) * Decimal(factory["factor"]) * (1 - discount)
        ).quantize(Decimal(".01"), rounding=ROUND_HALF_UP)
        if cost <= 0:
            reasons.append("成本待核")
    return dict(
        id=factory["id"],
        name=factory["name"],
        days=factory["days"],
        moq=moq,
        cost=cost,
        total=cost * n if cost is not None else None,
        reasons=reasons,
        eligible=not reasons,
        discount=discount,
    )


def compare_suppliers(p, qty, deadline):
    if deadline is not None:
        deadline = positive(deadline)
    offers = [offer(p, f, qty, deadline) for f in SUPPLIERS]
    offers.sort(key=lambda o: (not o["eligible"], o["total"] or 0, o["days"]))
    return offers


def quote_sheet(p, qty, factory_id, margin_pct, deadline=None):
    n, rate = positive(qty), margin_rate(margin_pct)
    if factory_id not in IDS:
        raise ValueError("供应商编号无效。")
    factory = next(f for f in SUPPLIERS if f["id"] == factory_id)
    current = offer(p, factory, n, positive(deadline) if deadline is not None else None)
    if not current["eligible"]:
        raise ValueError("所选工厂不满足条件，请重新比价。")

    def price(row, number):
        return calculate_quote(
            {"moq": row["moq"], "unit_cost": row["cost"]}, number, rate
        )

    q = price(current, n)
    tiers = []
    for number in sorted({current["moq"], n, 500, 1000}):
        item = offer(p, factory, number, deadline)
        if item["eligible"]:
            tiers.append({"qty": number, "cost": item["cost"], **price(item, number)})
    return dict(
        product=p,
        factory=current,
        quantity=n,
        margin_pct=str(margin_pct),
        deadline=deadline,
        tiers=tiers,
        **q,
    )


def drafts(p, n, sheet=None):
    desc = f"{p['color']} {p['material']} rugs ({p['dimensions']})"
    intro = f"Thank you for your interest in our {desc}. "
    supplier = ""
    if sheet:
        buyer = (
            f"For {n} units, our indicative price is USD {sheet['unit_price']:,.2f} per unit, "
            f"or USD {sheet['total_price']:,.2f} in total, excluding freight and taxes. "
            "Production and delivery dates are subject to confirmation."
        )
    elif n is None:
        buyer = f"Our standard minimum order is {p['moq']} units. How many units would you like to order?"
    else:
        gap = n < p["moq"]
        buyer = (f"Our standard minimum is {p['moq']} units. " if gap else "") + (
            f"We will check availability, pricing and lead time for {n} units with the factory."
        )
        supplier = (
            f"Could you confirm availability, unit price and production lead time for "
            f"{n} units of {p['sku']}, {desc}?"
        )
        if gap:
            supplier += (
                f" Is a trial order possible? Please confirm any small-order surcharge "
                f"and provide a comparison price for {p['moq']} units."
            )
    return {"buyer": intro + buyer, "supplier": supplier}
