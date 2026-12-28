"""Counteroffers and catalog-only listing copy. Never send drafts externally."""

import re
from datetime import date, timedelta
from decimal import Decimal

import crm
import storage
from business import SUPPLIERS, compare_suppliers, quote_sheet
from copilot import margin_rate, positive
from insights import decision


def parse_price(text, value):
    if re.search(
        r"€|£|¥|人民币|欧元|EUR|CNY|GBP|RMB|\b(?:AUD|CAD|JPY|HKD|NZD|SGD)\b|\b(?:CA|AU|HK|NZ|SG|C|A)\$",
        text,
        re.IGNORECASE,
    ):
        raise ValueError("目前仅比较美元单价。")
    if re.search(
        r"(?:USD|\$)\s*[-−]|[-−]\s*(?:\$|USD|\d+(?:\.\d+)?\s*(?:美元|美金|USD))",
        text,
        re.IGNORECASE,
    ):
        raise ValueError("客户留言中的单价必须为正数。")
    found = re.findall(
        r"(?:USD\s*|\$\s*)(\d+(?:\.\d+)?)(?![\d.,]\d)|(\d+(?:\.\d+)?)\s*(?:美元|美金|USD\b)",
        text,
        re.IGNORECASE,
    )
    numbers = {a or b for a, b in found}
    if len(numbers) > 1 or re.search(
        r"\d,\d{3}|\btotal\b|总价|总额", text, re.IGNORECASE
    ):
        raise ValueError("请只保留一个美元单价，不要使用千位分隔符或总价。")
    raw = next(iter(numbers)) if numbers else str(value or "")
    if (
        numbers
        and value not in (None, "")
        and (
            not re.fullmatch(r"\d{1,7}(?:\.\d{1,2})?", str(value))
            or Decimal(str(value)) != Decimal(raw)
        )
    ):
        raise ValueError("客户留言和表单中的单价不一致，请核对。")
    if not re.fullmatch(r"\d{1,7}(?:\.\d{1,2})?", raw) or Decimal(raw) <= 0:
        raise ValueError("请输入正数美元单价，最多两位小数。")
    return Decimal(raw).quantize(Decimal(".01"))


def scenarios(db, data):
    p = storage.product(db, data["sku"])
    qty = positive(data["quantity"])
    limit = (
        positive(data["deadline"]) if data.get("deadline") not in ("", None) else None
    )
    floor = data["margin_pct"]
    margin_rate(floor)
    text = str(data.get("message") or "").strip()
    if len(text) > 700:
        raise ValueError("请将客户留言缩短到 700 字以内。")
    counter = parse_price(text, data.get("offer"))
    amounts = re.findall(r"(\d+)\s*(?:units?|pcs|pieces?|张|条)", text, re.IGNORECASE)
    deadlines = re.findall(r"(\d+)\s*(?:天|days?)", text, re.IGNORECASE)
    if any(int(n) != qty for n in amounts) or any(int(d) != limit for d in deadlines):
        raise ValueError("留言中的数量或生产天数与表单不一致，请核实后再计算。")
    if p["unit_cost"] is None:
        raise ValueError("缺少成本，无法评估还价。")

    def option(n, d, kind):
        best = compare_suppliers(p, n, d)[0]
        if not best["eligible"]:
            return None
        sheet = quote_sheet(p, n, best["id"], floor, d)
        minimum = sheet["unit_price"]
        price = max(counter, minimum)
        margin = (counter - best["cost"]) * 100 / counter
        gross = (price - best["cost"]) * n
        draft = (
            f"Thank you for your offer. For {n:,} units of {p['sku']}, we can propose "
            f"USD {price:,.2f} per unit, subject to confirmation of production within {best['days']} days. "
            "Freight, insurance and taxes are excluded. Would these terms work for you?"
        )
        return dict(
            kind=kind,
            factory=best,
            qty=n,
            deadline=d,
            minimum=minimum,
            offer=counter,
            meets=counter >= minimum,
            margin=f"{margin:.2f}",
            price=price,
            gross=gross,
            draft=draft,
        )

    base = option(qty, limit, "base")
    rows = [base] if base else []
    if not base or not base["meets"]:
        if limit:
            for days in sorted({s["days"] for s in SUPPLIERS if s["days"] > limit}):
                row = option(qty, days, "extend")
                if row and row["meets"]:
                    rows.append(row)
                    break
        for n in sorted({p["moq"], 500, 1000, *[s["min"] for s in SUPPLIERS]}):
            if n <= qty:
                continue
            row = option(n, limit, "volume")
            if row and row["meets"]:
                rows.append(row)
                break
    if not rows:
        raise ValueError("没有满足当前条件的方案，请核对起订量和生产期限。")
    return rows


def negotiate(data):
    with storage.connect() as db:
        rows = scenarios(db, data)
    text = str(data.get("message") or "").strip()
    choices = [r["kind"] for r in rows]
    default = next((r["kind"] for r in rows if r["meets"]), choices[0])
    preference, engine, tokens = decision(
        data,
        text,
        choices,
        "Pick a feasible negotiation strategy given the buyer's message. "
        "base keeps quantity and deadline, possibly counters on price. extend keeps quantity and accepts price with longer production. "
        "volume keeps deadline but increases quantity to accept price. Prefer extend when only price matters.",
        default,
    )
    return dict(rows=rows, choice=preference, engine=engine, tokens=tokens)


def save_offer(data):
    with storage.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row = next((o for o in scenarios(db, data) if o["kind"] == data["kind"]), None)
        if (
            not row
            or any(
                str(row[k]) != str(data.get("expected_" + k))
                for k in ("price", "qty", "gross")
            )
            or row["factory"]["id"] != data.get("factory")
        ):
            raise ValueError("条件有变化，请重新分析后再保存。")
        p = storage.product(db, data["sku"])
        sheet = quote_sheet(
            p, row["qty"], row["factory"]["id"], data["margin_pct"], row["deadline"]
        )
        sheet.update(
            unit_price=row["price"],
            total_price=row["price"] * row["qty"],
            gross_profit=row["gross"],
            negotiation=row["kind"],
            tiers=[],
        )
        today = date.today()
        quote = db.execute(
            "INSERT INTO quotes(data,created,expiry) VALUES(?,?,?)",
            (
                storage.encode(sheet),
                today.isoformat(),
                (today + timedelta(days=7)).isoformat(),
            ),
        ).lastrowid
        if data.get("client"):
            client = crm.find(db, data["client"])["id"]
            db.execute("INSERT INTO quote_clients VALUES(?,?)", (quote, client))
            db.execute(
                "UPDATE clients SET stage='议价中',updated=? WHERE id=?",
                (today.isoformat(), client),
            )
            crm.add_event(
                db,
                client,
                f"生成议价单 VL-{quote:05d} · {row['qty']} 张 × USD {row['price']:.2f}",
            )
    return {"id": quote}


def listing(data):
    with storage.connect() as db:
        p = storage.product(db, data["sku"])
    platform = data.get("platform", "B2B")
    if platform not in ("B2B", "Retail"):
        raise ValueError("请选择商品文案类型。")
    prompt = str(data.get("brief") or "")[:300]
    emphasis = (
        "color"
        if re.search(r"颜色|色彩|colou?r", prompt, re.IGNORECASE)
        else "size"
        if re.search(r"尺寸|大小|size|dimension", prompt, re.IGNORECASE)
        else "material"
    )
    style, engine, tokens = decision(
        data,
        prompt,
        ["size", "material", "color"],
        "Select the strongest catalog attribute to emphasize in this rug title. Do not supply facts.",
        emphasis,
    )
    color = p["color"].title()
    material = p["material"].title()
    size = p["dimensions"].replace("×", "x")
    titles = {
        "size": f"{size} Rug in {color} | {material}",
        "color": f"{color} Rug | {material}, {size}",
        "material": f"{material} Rug | {color}, {size}",
    }
    description = f"This {color.lower()} {material.lower()} rug measures {size}. Reference {p['sku']} when enquiring about this size and colour."
    if platform == "B2B":
        description += f" Standard minimum order: {p['moq']} units. Please share your required quantity and destination for a quotation."
    else:
        description += (
            " Please confirm availability and care instructions before purchasing."
        )
    return dict(
        title=titles[style],
        description=description,
        keywords=[f"{color.lower()} rug", f"{material.lower()} rug", f"{size} rug"],
        engine=engine,
        tokens=tokens,
    )
