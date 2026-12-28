"""Counteroffers and catalog-only listing copy. Never send drafts externally."""

import re
from datetime import date, timedelta
from decimal import Decimal

import crm
import storage
import terms
from business import SUPPLIERS, compare_suppliers, quote_sheet
from copilot import margin_rate, parse_rules, positive
from insights import decision

USD_PRICE = re.compile(
    r"(?:USD\s*|\$\s*)(\d+(?:\.\d+)?)(?!\d|[.,]\d)|(?<![\d.,])(\d+(?:\.\d+)?)\s*(?:美元|美金|USD\b)",
    re.IGNORECASE,
)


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
    if re.search(
        r"㎡|平方米|平米|sq\.?\s*(?:m|ft)|square (?:met|feet|foot)|(?:/|per\s+)\s*m[²2]",
        text,
        re.I,
    ):
        raise ValueError("目前仅支持每张地毯的美元单价，不能按面积报价。")
    found = USD_PRICE.findall(text)
    numbers = [a or b for a, b in found]
    if len(set(map(Decimal, numbers))) > 1 or re.search(
        r"\d,\d|\btotal\b|总价|总额", text, re.IGNORECASE
    ):
        raise ValueError("请只保留一个美元单价，不要使用千位分隔符或总价。")
    if not numbers and re.search(r"\$|USD|美元|美金", text, re.I):
        raise ValueError("请核对留言中的美元单价，例如 USD 22.00。")
    raw = numbers[0] if numbers else str(value or "")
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
    # Strip thousands separators only in explicitly labelled unit counts.
    text = re.sub(
        r"(?<![\d.,])\d{1,3}(?:,\d{3})+(?=\s*(?:张|条|件|块|units?\b|pcs?\b|pieces?\b|rugs?\b|carpets?\b))",
        lambda m: m[0].replace(",", ""),
        text,
        flags=re.I,
    )
    counter = parse_price(text, data.get("offer"))
    # Remove the price first so "$22 per rug" never means a quantity of 22.
    stated = parse_rules(USD_PRICE.sub(" ", text))
    if any(
        stated[k] != p[k] for k in ("sku", "color", "material", "size") if k in stated
    ):
        raise ValueError("留言中的商品编号或规格与所选商品不一致，请核实后再计算。")
    constraints = terms.constraints(text)
    if terms.matches(terms.FREIGHT, text) or re.search(
        r"per pair|/pair|每对|每双", text, re.I
    ):
        raise ValueError(
            "议价仅支持单张货价。含运费、运输或到货条件请使用「物流测算」。"
        )
    if constraints.get("clarification"):
        raise ValueError(constraints["clarification"])
    if "margin_pct" in constraints and Decimal(constraints["margin_pct"]) != Decimal(
        str(floor)
    ):
        raise ValueError("请核对留言和表单的毛利率。")
    locked = terms.locks(text)
    fixed_qty = locked["fixed_qty"] or data.get("fixed_qty") in (True, "on")
    fixed_days = locked["fixed_days"] or data.get("fixed_days") in (True, "on")
    if (
        stated.get("quantity", qty) != qty
        or constraints.get("deadline", limit) != limit
    ):
        raise ValueError("留言中的数量或生产天数与表单不一致，请核实后再计算。")
    if fixed_days and not limit:
        raise ValueError("请填写锁定的生产天数。")
    if p["unit_cost"] is None:
        raise ValueError("缺少成本，无法评估还价。")

    def option(n, d, kind):
        offers = compare_suppliers(p, n, d)
        best = next(
            (
                o
                for o in offers
                if not data.get("supplier") or o["id"] == data["supplier"]
            ),
            None,
        )
        if best is None:
            raise ValueError("未知供应商。")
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
            constraints=dict(fixed_qty=fixed_qty, fixed_days=fixed_days),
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
        if limit and not fixed_days:
            for days in sorted({s["days"] for s in SUPPLIERS if s["days"] > limit}):
                row = option(qty, days, "extend")
                if row and row["meets"]:
                    rows.append(row)
                    break
        for n in sorted({p["moq"], 500, 1000, *[s["min"] for s in SUPPLIERS]}):
            if fixed_qty or n <= qty:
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
            constraints=row["constraints"],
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
