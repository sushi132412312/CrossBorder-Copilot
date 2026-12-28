"""Illustrative Shanghai freight lanes. All calculations are in USD, no live rates."""

import re
from datetime import date, timedelta
from decimal import ROUND_CEILING, ROUND_HALF_UP
from decimal import Decimal as D

import storage
import terms
from business import compare_suppliers, quote_sheet
from copilot import margin_rate, positive

# USD per rug and transit days. Origin handling is modeled separately.
LANES = {
    "LAX": dict(
        label="洛杉矶",
        name="Los Angeles",
        sea="2.40",
        air="9.20",
        sea_days=18,
        air_days=4,
    ),
    "HAM": dict(
        label="汉堡", name="Hamburg", sea="3.10", air="10.50", sea_days=32, air_days=5
    ),
    "TYO": dict(
        label="东京", name="Tokyo", sea="1.20", air="5.40", sea_days=5, air_days=2
    ),
}
FX = {"CNY": "7.20", "EUR": "0.92", "GBP": "0.78"}
CENT = D(".01")


def amount(v, places=2, required=False):
    s = str(v)
    if not re.fullmatch(r"\d{1,7}(?:\.\d{1," + str(places) + r"})?", s) or (
        required and D(s) <= 0
    ):
        raise ValueError(
            "请检查费用、客户单价或汇率。费用不可为负，单价与汇率必须为正。"
        )
    return D(s)


def days(data, k):
    return positive(data[k]) if data.get(k) not in ("", None) else None


def compare(db, data):
    if data.get("required_mode") not in ("", None, "INCLUDED", "FOB", "CIF", "AIR"):
        raise ValueError("请核对指定的运输方案。")
    p = storage.product(db, data["sku"])
    qty = positive(data["quantity"])
    margin = margin_rate(data.get("margin_pct", 25))
    lane = LANES.get(data.get("lane"))
    currency = data.get("currency", "CNY")
    if not lane or currency not in FX:
        raise ValueError("请选择演示目的地和币种。")
    fx = amount(data.get("fx", FX[currency]), 4, True)
    offer = (
        amount(data["offer"], required=True)
        if data.get("offer") not in ("", None)
        else None
    )
    deadline, arrival, transit = (
        days(data, k) for k in ("deadline", "arrival_days", "transit_days")
    )
    scope = data.get("arrival_scope", "port")
    if scope not in ("port", "door"):
        raise ValueError("请核对交付范围。")
    packing = amount(data.get("packing", "0.50")) * qty
    origin = amount(data.get("origin", "100"))
    insurance = amount(data.get("insurance", "50"), required=True)
    pinned = data.get("factory")
    offers = compare_suppliers(p, qty, deadline)
    if pinned and not any(o["id"] == pinned for o in offers):
        raise ValueError("请选择有效供应商。")
    options = [o for o in offers if o["eligible"] and (not pinned or o["id"] == pinned)]
    if data.get("priority") == "fastest":
        options.sort(key=lambda o: o["days"])
    if not options:
        raise ValueError("成本缺失或工厂不满足数量、生产期限，请检查目录和工厂。")
    rows = []
    for mode in ("FOB", "CIF", "AIR"):
        air = mode == "AIR"
        key = "air" if air else "sea"
        duration = positive(data.get(key + "_days", lane[key + "_days"]))
        rate = amount(data.get(key, lane[key]), required=True)
        freight = rate * qty if mode != "FOB" else D(0)
        premium = insurance if mode == "CIF" else D(0)
        feasible = [
            o for o in options if not arrival or duration + o["days"] <= arrival
        ]
        factory = (feasible or options)[0]
        reasons = []
        if scope == "door":
            reasons.append("送达地址、清关与末端配送待核实")
        if not feasible:
            reasons.append("超过抵达时限")
        if transit and duration > transit:
            reasons.append("超过运输上限")
        if mode == "FOB" and (arrival or transit):
            reasons.append("买方订舱，运输时间待确认")
        if data.get("required_mode") == "INCLUDED":
            if mode == "FOB":
                reasons.append("客户要求包含国际运费")
        elif data.get("required_mode") and mode != data["required_mode"]:
            reasons.append("与询盘指定方式不同")
        total = factory["total"] + packing + origin + freight + premium
        minimum = (total / (qty * (1 - margin))).quantize(CENT, rounding=ROUND_CEILING)
        unit = offer or minimum
        revenue = unit * qty
        profit = revenue - total
        ratio = profit * 100 / revenue
        price = max(unit, minimum)
        title = {
            "FOB": "FOB Shanghai",
            "CIF": "CIF " + lane["name"],
            "AIR": "Air to " + lane["name"] + " airport",
        }[mode]
        rows.append(
            dict(
                mode=mode,
                title=title,
                route=lane["name"],
                factory=factory,
                goods=factory["total"],
                packing=packing,
                origin=origin,
                freight=freight,
                insurance=premium,
                total=total,
                unit_cost=(total / qty).quantize(CENT, rounding=ROUND_HALF_UP),
                minimum=minimum,
                unit=unit,
                price=price,
                revenue=revenue,
                profit=profit,
                margin=f"{ratio:.2f}",
                meets=unit >= minimum,
                days=duration,
                elapsed=duration + factory["days"],
                currency=currency,
                fx=fx,
                converted=(total * fx).quantize(CENT, rounding=ROUND_HALF_UP),
                converted_profit=(profit * fx).quantize(CENT, rounding=ROUND_HALF_UP),
                reasons=reasons,
            )
        )
    return rows


def estimate(data):
    with storage.connect() as db:
        rows = compare(db, data)
    return dict(rows=rows, expected=storage.encode(rows))


def save(data):
    with storage.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        rows = compare(db, data)
        if storage.encode(rows) != data.get("expected"):
            raise ValueError("成本或运输方案有变化，请重新测算。")
        row = next((r for r in rows if r["mode"] == data.get("mode")), None)
        if not row or row["reasons"]:
            raise ValueError("运输条件待核实，暂时不能保存该方案。")
        qty = positive(data["quantity"])
        p = storage.product(db, data["sku"])
        sheet = quote_sheet(
            p,
            qty,
            row["factory"]["id"],
            data.get("margin_pct", 25),
            days(data, "deadline"),
        )
        revenue = row["price"] * qty
        sheet.update(
            constraints={k: data.get(k) is True for k in ("fixed_qty", "fixed_days")},
            unit_price=row["price"],
            total_cost=row["total"],
            total_price=revenue,
            gross_profit=revenue - row["total"],
            tiers=[],
            shipping=row,
            shipping_inputs={
                k: v
                for k, v in data.items()
                if k
                in (
                    "lane",
                    "deadline",
                    "arrival_days",
                    "arrival_scope",
                    "transit_days",
                    "packing",
                    "origin",
                    "insurance",
                    "sea",
                    "air",
                    "sea_days",
                    "air_days",
                    "fx",
                    "currency",
                    "required_mode",
                    "priority",
                    "offer",
                )
            },
        )
        today = date.today()
        key = db.execute(
            "INSERT INTO quotes(data,created,expiry) VALUES(?,?,?)",
            (
                storage.encode(sheet),
                today.isoformat(),
                (today + timedelta(days=7)).isoformat(),
            ),
        ).lastrowid
    return {"id": key}


def shipping_request(text):
    return terms.matches(terms.FREIGHT, text) and not terms.matches(
        r"是什么|什么意思|区别|怎么算|政策|what is|difference|policy|how (?:does|do)",
        text,
    )


def capture(state, text):
    """Carry only recognized inputs. An unsupported route never defaults to LA."""
    if terms.matches("取消物流|仅商品|不含运费|不考虑运费|goods only", text):
        for k in (
            "shipping",
            "lane",
            "required_mode",
            "offer",
            "arrival_days",
            "arrival_scope",
            "transit_days",
            "unsupported_terms",
        ):
            state.pop(k, None)
        return
    lanes = [
        k
        for k, v in LANES.items()
        if terms.matches(v["label"] + "|" + v["name"] + r"|\b" + k + r"\b", text)
    ]
    if len(lanes) > 1:
        return "请一次选择一个目的地。"
    if (
        shipping_request(text)
        or lanes
        or state.get("arrival_days")
        or state.get("transit_days")
    ):
        state["shipping"] = True
    if not state.get("shipping"):
        return
    if lanes:
        state["lane"] = lanes[0]
    elif terms.matches(r"发往|送到|运至|运到|ship to|destination|目的地", text):
        state.pop("lane", None)
    modes = [
        m
        for m, r in [
            ("CIF", "CIF"),
            ("FOB", "FOB"),
            ("AIR", r"空运|air freight|by air"),
        ]
        if terms.matches(r, text)
    ]
    if len(modes) > 1:
        return "请确认指定贸易条款或运输方式，空运不能套用海运条款。"
    if modes:
        state["required_mode"] = modes[0]
        state.pop("unsupported_terms", None)
    elif terms.matches(
        "包含运费|含运|包邮|包运费|freight included|including freight", text
    ):
        state["required_mode"] = "INCLUDED"
    if terms.matches(r"DDP|DDU|DAP|FCA|CIP|EXW|含税|包税", text):
        state["unsupported_terms"] = True
    if state.get("unsupported_terms"):
        return "该费用范围待核实。当前可测算 FOB 上海、CIF 到港或空运到机场。"
    if terms.matches(r"\$|美元|USD|美金|欧元|EUR|人民币|CNY|€|¥", text):
        from selling import parse_price

        state["offer"] = str(parse_price(text, None))
    if not state.get("lane"):
        return (
            "到货期限已记录，生产与运输时间需分别核对。"
            if state.get("arrival_days")
            else ""
        ) + "请确认目的地，演示航线支持洛杉矶、汉堡或东京。"
    if state.get("arrival_scope") == "door":
        return "到货期限已记录。演示运价不含清关及末端配送，请确认能否改为到港时限，或输入「仅商品」查看货价。"


def from_chat(state):
    args = {
        k: state[k]
        for k in (
            "sku",
            "quantity",
            "fixed_qty",
            "fixed_days",
            "margin_pct",
            "deadline",
            "lane",
            "offer",
            "priority",
            "required_mode",
            "arrival_days",
            "arrival_scope",
            "transit_days",
        )
        if k in state
    }
    if state.get("pinned"):
        args["factory"] = state.get("factory")
    rows = estimate(args)["rows"]
    chosen = next(
        (r for r in rows if r["mode"] == args.get("required_mode", "CIF")), rows[1]
    )
    if chosen["reasons"] and args.get("required_mode") in (None, "INCLUDED"):
        chosen = next(
            (r for r in rows if r["mode"] == "AIR" and not r["reasons"]), chosen
        )
    r = chosen
    if r["reasons"]:
        return args, "运输方案未满足条件，请调整后重算。" + "、".join(r["reasons"])
    transport = (
        "国际运输由买方安排。" if r["mode"] == "FOB" else f"运输约 {r['days']} 天。"
    )
    return args, (
        f"演示测算 · {r['title']}，{r['factory']['name']}生产 {r['factory']['days']} 天，{transport}"
        f"综合成本 USD {r['total']:,.2f}，按每张 USD {r['unit']:.2f}，毛利率 {r['margin']}%。"
        f"目标毛利率 {state['margin_pct']}% 的最低报价为 USD {r['minimum']:.2f} / 张。仅供模拟，税费及末端配送未计。"
    )
