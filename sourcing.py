"""Bounded procurement workflow. The model never supplies quantities, eligibility or prices."""

import json
import re
from datetime import date, timedelta
from decimal import Decimal as D, ROUND_CEILING
from time import perf_counter

import agent
import business
import documents
import logistics
import limits
import selling
import storage
import terms
from copilot import margin_rate, parse_rules, positive, model_available

SKU = re.compile(r"(?i)(?<![a-z0-9])[a-z]+-\d+(?![a-z0-9])")
CENT = D(".01")


def requirements(body):
    text = body.get("message")
    if not isinstance(text, str) or not 1 <= len(text.strip()) <= 1500:
        raise ValueError("请输入 1–1500 字的采购需求。")
    original = text
    hard, text = limits.extract(text)
    text = re.sub(
        r"(?i)\b(\d+)\s+(?:units?|pieces?|rugs?|pcs)\s+of\s+([a-z]+-\d+)\b",
        r"\2 \1 units",
        text,
    )
    constraints = terms.constraints(text)
    constraints["limits"] = hard
    if constraints.get("clarification"):
        raise ValueError(constraints["clarification"])
    margin = constraints.get("margin_pct", "25")
    margin_rate(margin)
    if re.search(r"(?i)USD\s*\d|\$|\d\s*(?:美元|USD|美金)|EUR|CNY|¥|€", text):
        constraints["offer"] = str(selling.parse_price(text, None))
    if hard.get("transport"):
        constraints["shipping"] = True
    question = logistics.capture(constraints, text)
    if question:
        raise ValueError(question)
    if hard.get("transport"):
        air = hard["transport"] == "air"
        explicit = constraints.get("required_mode")
        if explicit in ("CIF", "FOB", "AIR") and air != (explicit == "AIR"):
            raise ValueError("指定运输方式和贸易条款冲突，请核对。")
        if explicit in (None, "INCLUDED"):
            constraints["required_mode"] = "AIR" if air else "CIF"
    if constraints.get("shipping") and not constraints.get("required_mode"):
        constraints["required_mode"] = "INCLUDED"
    source = body.get("source", "all")
    if source not in ("all", "verified", "catalog"):
        raise ValueError("请确认比价范围。")
    if terms.matches(
        "仅用已核实|只用已审核|仅限已核实|只用已核实|verified only", original
    ):
        source = "verified"
    slots = list(SKU.finditer(text))
    if len(slots) > 8:
        raise ValueError("每份报价最多 8 款。")
    if len(slots) > 1:
        if parse_rules(text[: slots[0].start()]):
            raise ValueError("多款商品请按 SKU 在前、数量在后的顺序逐行填写。")
        if constraints.get("offer"):
            raise ValueError("多款报价请移除单一目标价，使用统一毛利率。")
        chunks = [
            text[
                m.start() : (slots[i + 1].start() if i + 1 < len(slots) else len(text))
            ]
            for i, m in enumerate(slots)
        ]
    else:
        chunks = [text]
    items = []
    for chunk in chunks:
        row = parse_rules(re.sub(r"\d+(?:\.\d+)?\s*[%％]", " ", chunk))
        if not row.get("quantity"):
            raise ValueError(
                f"请补充 {row.get('sku', '商品')} 的采购数量，例如 500 张。"
            )
        if not row.get("sku") and not all(
            k in row for k in ("color", "material", "size")
        ):
            raise ValueError("请提供 SKU 或完整的颜色、材质和尺寸。")
        items.append(row)
    if len({i.get("sku") for i in items}) != len(items):
        raise ValueError("请合并相同 SKU 的数量后重试。")
    return dict(items=items, margin=margin, source=source, conditions=constraints)


def plan(body, req, step):
    text = body["message"]
    priority = "cost"
    if body.get("use_model") is True and model_available():
        for attempt in range(2):
            try:
                choice, usage = agent.choose(
                    text,
                    ["cost", "fastest"],
                    "Plan the ranking step. Select fastest for an explicit preference for speed or urgency. Otherwise choose cost. A deadline alone is not a speed preference.",
                )
                step.update(tokens=usage.get("total_tokens", 0), model_choice=choice)
                priority = choice
                break
            except (
                OSError,
                ValueError,
                TypeError,
                KeyError,
                IndexError,
                AttributeError,
            ):
                step["retries"] = 1
        else:
            step["fallback"] = True
    if terms.matches(terms.FASTEST + "|加急|urgent", text):
        priority = "fastest"
    elif terms.matches(terms.CHEAPEST, text):
        priority = "cost"
    req["priority"] = priority
    req["sources"] = [s for s in ("verified", "catalog") if req["source"] in ("all", s)]
    mode = req["conditions"].get("required_mode")
    req["modes"] = ["CIF", "AIR"] if mode == "INCLUDED" else ([mode] if mode else [])
    step["plan"] = (
        ["lookup", *req["sources"], "rank"]
        + (["freight"] if mode else [])
        + ["price", "validate", "draft"]
    )
    step["detail"] = (
        ("交期优先" if priority == "fastest" else "成本优先")
        + " · "
        + str(len(req["items"]))
        + " 款"
    )
    return req


def lookup(db, req):
    products = []
    for item in req["items"]:
        spec = {k: v for k, v in item.items() if k != "quantity"}
        if "sku" in spec:
            choices = [storage.product(db, spec["sku"])]
        else:
            choices = [
                business.product_view(json.loads(r[0]))
                for r in db.execute("SELECT data FROM products")
            ]
        matches = [p for p in choices if all(p[k] == v for k, v in spec.items())]
        if len(matches) != 1:
            raise ValueError("规格不匹配或对应多款商品，请核实 SKU。")
        products.append(dict(product=matches[0], quantity=item["quantity"], options=[]))
    return products


def add_offers(db, lines, req, verified):
    deadline = req["conditions"].get("deadline")
    records = documents.records("offers", db) if verified else []
    count = 0
    for line in lines:
        p, n = line["product"], line["quantity"]
        if not verified:
            options = business.compare_suppliers(p, n, deadline)
            line["options"].extend(options)
            count += len(options)
            continue
        for r in records:
            if r["status"] != "approved" or r["sku"] != p["sku"]:
                continue
            reasons = []
            if n < r["moq"]:
                reasons.append(f"还差 {r['moq'] - n} 张")
            if deadline and r["days"] > deadline:
                reasons.append(f"超期 {r['days'] - deadline} 天")
            cost = D(r["unit_cost"])
            line["options"].append(
                dict(
                    id=f"D{r['id']}",
                    name=r["supplier"],
                    cost=cost,
                    total=cost * n,
                    days=r["days"],
                    moq=r["moq"],
                    eligible=not reasons,
                    reasons=reasons,
                    source=r["source"] + " · " + r["location"],
                    expiry=r["expiry"],
                    revision=r["revision"],
                    warning=documents.alert(cost, p["unit_cost"]),
                )
            )
            count += 1
    return count


def select(lines, req, duration=0):
    cond = req["conditions"]
    hard = cond.get("limits", {})
    groups = []
    for line in lines:
        for o in line["options"]:
            reason = limits.vendor_error(hard, o)
            if reason and reason not in o["reasons"]:
                o["eligible"] = False
                o["reasons"].append(reason)
        eligible = [
            o
            for o in line["options"]
            if o["eligible"]
            and (
                not cond.get("arrival_days")
                or o["days"] + duration <= cond["arrival_days"]
            )
        ]
        if not eligible:
            sku = line["product"]["sku"]
            if hard.get("supplier"):
                raise ValueError(
                    f"{sku} 指定供应商 {hard['supplier']} 没有符合数量、交期和有效期的可用报价。请核对名称及审核记录。"
                )
            raise ValueError(
                f"{sku} 暂无满足条件的报价，请核实供应商有效期、起订量和交期，或调整采购条件。"
            )
        eligible.sort(key=lambda o: (o["total"], o["days"]))
        groups.append(eligible)
    for line, pick in zip(lines, choose(groups, hard, req["priority"])):
        line["chosen"] = pick
    return groups


def choose(groups, hard, priority):
    def key(options):
        cost = sum(o["total"] for o in options)
        days = max(o["days"] for o in options)
        return (days, cost) if priority == "fastest" else (cost, days)

    if not hard.get("common"):
        return [min(group, key=lambda o: key([o])) for group in groups]
    by_name = []
    for group in groups:
        index = {}
        for o in group:
            index.setdefault(limits.canonical(o["name"]), o)
        by_name.append(index)
    names = set.intersection(*(set(g) for g in by_name))
    if not names:
        raise ValueError(
            "没有一家供应商可以同时满足全部商品的数量和期限。请补充同厂报价或核实是否允许拆单。"
        )
    return min(([g[name] for g in by_name] for name in sorted(names)), key=key)


def shipping(lines, req, mode):
    cond = req["conditions"]
    lane = logistics.LANES[cond["lane"]]
    key = "air" if mode == "AIR" else "sea"
    duration = lane[key + "_days"]
    if mode == "FOB" and (cond.get("arrival_days") or cond.get("transit_days")):
        raise ValueError("FOB 由买方安排运输，无法确认到港时限。")
    if duration > cond.get("transit_days", duration):
        raise ValueError("运输时间超出要求。")
    select(lines, req, duration)
    qty = sum(line["quantity"] for line in lines)
    rate = D(0) if mode == "FOB" else D(lane[key])
    premium = D(50) if mode == "CIF" else D(0)
    return dict(
        title={
            "CIF": "CIF " + lane["name"],
            "FOB": "FOB Shanghai",
            "AIR": "Air to " + lane["name"] + " airport",
        }[mode],
        mode=mode,
        days=duration if mode != "FOB" else None,
        freight=qty * rate,
        insurance=premium,
        packing=qty * D(".50"),
        origin=D(100),
    )


def calculate(req, lines, ship):
    margin = margin_rate(req["margin"])
    extras = (
        sum((ship[k] for k in ("freight", "packing", "origin", "insurance")), D(0))
        if ship
        else D(0)
    )
    total_qty = sum(line["quantity"] for line in lines)
    # Split one shipment by cumulative quantity, keeping every allocated cent.
    allocated = units = 0
    for line in lines:
        n = line["quantity"]
        units += n
        subtotal = (extras * units / total_qty).quantize(CENT)
        cost = line["chosen"]["total"] + subtotal - allocated
        allocated = subtotal
        floor = (cost / n / (1 - margin)).quantize(CENT, rounding=ROUND_CEILING)
        unit = max(floor, D(req["conditions"].get("offer", "0")))
        line.update(
            total_cost=cost, minimum=floor, unit_price=unit, total_price=n * unit
        )
    total = sum(l["total_price"] for l in lines)
    cost = sum(l["total_cost"] for l in lines)
    today = date.today()
    expiry = min(
        [today + timedelta(days=7)]
        + [
            date.fromisoformat(l["chosen"]["expiry"])
            for l in lines
            if l["chosen"].get("expiry")
        ]
    )
    return dict(
        lines=lines,
        shipping=ship,
        margin=req["margin"],
        quantity=total_qty,
        created=today.isoformat(),
        expiry=expiry.isoformat(),
        total_cost=cost,
        total_price=total,
        gross_profit=total - cost,
        priority=req["priority"],
        conditions=req["conditions"],
        source=req["source"],
    )


def validate(sheet):
    limits.check(sheet)
    rate = margin_rate(sheet["margin"])
    if any(
        not l["chosen"]["eligible"] or l["total_cost"] > l["total_price"] * (1 - rate)
        for l in sheet["lines"]
    ):
        raise ValueError("未通过供货条件或毛利校验。")
    goods = sum(l["chosen"]["cost"] * l["quantity"] for l in sheet["lines"])
    ship = sheet["shipping"]
    if ship:
        goods += sum(ship[k] for k in ("freight", "packing", "origin", "insurance"))
    if (
        goods != sheet["total_cost"]
        or sum(l["unit_price"] * l["quantity"] for l in sheet["lines"])
        != sheet["total_price"]
    ):
        raise ValueError("明细与合计不一致。")
    return sheet


def alternatives(req, lines, ship):
    groups = select(lines, req, (ship or {}).get("days") or 0)
    hard = req["conditions"]["limits"]
    options = []
    selected = None
    seen = set()
    for priority in (req["priority"], "cost", "fastest"):
        picks = choose(groups, hard, priority)
        ids = tuple(p["id"] for p in picks)
        if ids in seen:
            continue
        seen.add(ids)
        sheet = calculate(
            dict(req, priority=priority),
            [dict(l, chosen=p) for l, p in zip(lines, picks)],
            ship,
        )
        reason = ""
        try:
            limits.check(sheet)
        except ValueError as exc:
            reason = str(exc)
        if not reason and not selected:
            selected = sheet
        unit = max(l["unit_price"] for l in sheet["lines"])
        options.append(
            dict(
                priority=priority,
                names=list(dict.fromkeys(p["name"] for p in picks)),
                days=max(p["days"] for p in picks),
                total=sheet["total_price"],
                unit=unit,
                reason=reason,
                unit_gap=max(D(0), unit - D(hard.get("unit_cap", unit))),
                total_gap=max(
                    D(0),
                    sheet["total_price"]
                    - D(hard.get("total_cap", sheet["total_price"])),
                ),
            )
        )
    if not selected:
        exc = ValueError(
            "预算与毛利要求冲突，已暂停报价。请与客户确认预算，或经批准后调整毛利率重新测算。"
        )
        exc.alternatives = options
        raise exc
    selected["alternatives"] = options
    return selected


def execute(db, req, run):
    lines = run("lookup", "匹配目录与规格", lambda s: lookup(db, req))
    for source in req["sources"]:
        title = "检索已核实 PDF 报价" if source == "verified" else "查询演示工厂阶梯价"
        run(
            source,
            title,
            lambda s: s.update(
                detail=f"{add_offers(db, lines, req, source == 'verified')} 条候选"
            ),
        )
    run("rank", "检查起订量、期限并排序", lambda s: select(lines, req))
    ship = None
    for i, mode in enumerate(req["modes"]):
        try:
            ship = run(
                "replan" if i else "freight",
                "海运不可行，改查空运" if i else "测算运输与到港时间",
                lambda s: shipping(lines, req, mode),
            )
            break
        except ValueError:
            if i + 1 == len(req["modes"]):
                raise
    sheet = run("price", "对比备选方案与预算", lambda s: alternatives(req, lines, ship))
    run("validate", "复核供货条件和金额", lambda s: validate(sheet))
    sheet["draft"] = run("draft", "生成英文报价草稿", lambda s: draft(sheet))
    return sheet


def draft(sheet):
    scope = (
        sheet["shipping"]["title"]
        if sheet["shipping"]
        else "goods only, excluding freight and insurance"
    )
    items = [
        f"{l['product']['sku']} — {l['quantity']:,} rugs at USD {l['unit_price']:,.2f} each"
        for l in sheet["lines"]
    ]
    return "\n".join(
        [
            "Thank you for your inquiry. Here is our indicative quotation for your review.",
            *items,
            f"Total USD {sheet['total_price']:,.2f} ({scope}). Valid through {sheet['expiry']}.",
            "Duties, taxes, destination handling and final delivery are excluded. Timing is subject to written confirmation.",
            "Demo only. No binding offer.",
        ]
    )


def start(body, emit=lambda event: None):
    started = perf_counter()
    steps = []

    def run(tool, title, fn):
        step = dict(tool=tool, title=title, state="running", index=len(steps))
        steps.append(step)
        emit(dict(step))
        tick = perf_counter()
        try:
            result = fn(step)
            step["state"] = "done"
            return result
        except ValueError as exc:
            step.update(state="blocked", detail=str(exc))
            raise
        finally:
            step["ms"] = round((perf_counter() - tick) * 1000, 2)
            emit(dict(step))

    task = dict(
        message=str(body.get("message", ""))[:1500],
        steps=steps,
        source=body.get("source", "all"),
    )
    try:
        req = run("extract", "解析采购条件", lambda s: requirements(body))
        task["limits"] = req["conditions"]["limits"]
        run("plan", "规划比价与运输步骤", lambda s: plan(body, req, s))
        with storage.connect() as db:
            db.execute("BEGIN")
            sheet = execute(db, req, run)
        task.update(status="ready", sheet=sheet, request=req, source=req["source"])
    except ValueError as exc:
        task.update(status="clarify", question=str(exc))
        task["alternatives"] = getattr(exc, "alternatives", [])
    task.update(
        ms=round((perf_counter() - started) * 1000, 2),
        tokens=sum(s.get("tokens") or 0 for s in steps),
    )
    with storage.connect() as db:
        task["id"] = db.execute(
            "INSERT INTO tasks(data) VALUES(?)", (storage.encode(task),)
        ).lastrowid
    return task


def get(db, key):
    row = db.execute("SELECT * FROM tasks WHERE id=?", (positive(key),)).fetchone()
    if not row:
        raise ValueError("找不到该任务。")
    return dict(
        json.loads(row["data"]),
        id=row["id"],
        created=row["created"],
        confirmed=row["confirmed"],
    )


def confirm(body):
    with storage.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        task = get(db, body.get("id"))
        if task["status"] != "ready":
            raise ValueError("请先补充采购条件。")
        if not task["confirmed"]:
            checked = requirements(task)
            for k in ("items", "conditions", "margin", "source"):
                if checked[k] != task["request"][k]:
                    raise ValueError("原始要求或校验规则已变化，请重新执行任务。")
            fresh = execute(db, task["request"], lambda tool, title, fn: fn({}))
            if json.loads(storage.encode(fresh)) != task["sheet"]:
                raise ValueError("报价、成本或有效期发生变化，请重新执行任务。")
            db.execute(
                "UPDATE tasks SET confirmed=datetime('now','localtime') WHERE id=?",
                (task["id"],),
            )
        return get(db, task["id"])


def history():
    with storage.connect() as db:
        return [
            dict(r)
            for r in db.execute("""SELECT id,created,confirmed,
            json_extract(data,'$.status') status,json_extract(data,'$.message') message,
            json_extract(data,'$.ms') ms,json_extract(data,'$.tokens') tokens,
            json_extract(data,'$.sheet.total_price') total
            FROM tasks ORDER BY id DESC""")
        ]
