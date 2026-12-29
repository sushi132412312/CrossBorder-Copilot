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
import negotiation
import workflow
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
    text = re.sub(
        r"空运也可以|海运空运都可以|海空运均可|air (?:is )?(?:also )?acceptable",
        "含运费",
        text,
        flags=re.I,
    )
    text = re.sub(
        r"最快到港|尽快到港|最早到港|最快抵达|最快送达|earliest arrival|fastest arrival",
        "含运费",
        text,
        flags=re.I,
    )
    if re.search(
        r"(?:不能|不可|不能再|不得|别|不许|必须|拒绝|禁止|不接受|只允许|只能|只能找|必须找|must not|cannot|only use|never use)",
        text,
        re.I,
    ):
        for clause in negotiation.evidence(text):
            if not clause["fields"] and re.search(
                r"不能|不可|不得|禁止|必须|拒绝|别|不许|只能|must not|cannot|never use",
                clause["source"],
                re.I,
            ):
                raise ValueError(
                    "限制条件不明确，请核对并重写「" + clause["source"] + "」。"
                )
    hard, text = limits.extract(text)
    text = re.sub(
        r"(?i)\b(\d+)\s+(?:units?|pieces?|rugs?|pcs)\s+of\s+([a-z]+-\d+)\b",
        r"\2 \1 units",
        text,
    )
    constraints = terms.constraints(text)
    if terms.matches(
        "最快到港|尽快到港|最早到港|最快抵达|最快送达|earliest arrival|fastest arrival|到港优先",
        original,
    ):
        constraints["objective"] = "arrival"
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
                reading, usage = agent.choose(
                    text,
                    ["cost", "fastest", "balanced"],
                    "Read the purchase request. Extract first SKU, quantity, hard USD unit_cap and total_cap, required supplier, excluded supplier and shipping mode. Copy literal values without labels. Missing strings must be empty. Never invent amounts. A target is not a cap. Use fastest only if explicitly requested, balanced for compromise, otherwise cost. A deadline alone is not urgency.",
                    max_tokens=140,
                    schema=negotiation.schema(text),
                )
                if isinstance(reading, dict):
                    choice, accepted, rejected = negotiation.audit(reading, req, text)
                    step.update(verified=accepted, discarded=rejected)
                elif reading in ("cost", "fastest", "balanced"):
                    choice = reading
                else:
                    raise ValueError("无效模型输出")
                step.update(tokens=usage.get("total_tokens", 0), model_choice=choice)
                priority = (
                    choice
                    if not isinstance(reading, dict)
                    or terms.matches(
                        r"优先|快速|赶时间|急|尽快|rush|urgent|speed|soon|fast|short|均衡|balance",
                        text,
                    )
                    else "cost"
                )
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
    if req["conditions"].get("objective") == "arrival":
        priority = "fastest"
    elif terms.matches("均衡|平衡|balanced|compromise", text):
        priority = "balanced"
    elif terms.matches(terms.FASTEST + "|加急|urgent|交期优先", text):
        priority = "fastest"
    elif terms.matches(terms.CHEAPEST + "|成本优先", text):
        priority = "cost"
    req["priority"] = priority
    req["tiers"] = (
        len(req["items"]) == 1
        and terms.matches(
            r"加量|增量|增加采购数量|多买|数量阶梯|增加数量|larger order|higher quantity|volume break",
            text,
        )
        and not terms.matches(terms.LOCK_QTY, text)
    )
    req["sources"] = [s for s in ("verified", "catalog") if req["source"] in ("all", s)]
    mode = req["conditions"].get("required_mode")
    req["modes"] = ["CIF", "AIR"] if mode == "INCLUDED" else ([mode] if mode else [])
    step["plan"] = (
        ["lookup", *req["sources"], "rank"]
        + (
            ["freight", "compare_transport"]
            if len(req["modes"]) == 2
            else ["freight"]
            if mode
            else []
        )
        + ["price", "validate", "draft"]
    )
    step["detail"] = (
        {"fastest": "交期优先", "cost": "成本优先", "balanced": "成本与交期均衡"}[
            priority
        ]
        + (" · 生产与运输联合优化" if len(req["modes"]) == 2 else "")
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


def candidates(req, lines, ship):
    """Find the cheapest admissible allocation at each production deadline.

    Costs and prices are additive because the shipment allocation depends on quantities only.
    Keep non-dominated (cost, sales price) states per supplier set where a count cap applies.
    """
    groups = select(lines, req, (ship or {}).get("days") or 0)
    hard = req["conditions"]["limits"]
    count = 1 if hard.get("common") else hard.get("max_suppliers", len(groups))
    cap = limits.ceiling(hard, "unit_cap") if "unit_cap" in hard else D("Infinity")
    budget = limits.ceiling(hard, "total_cap") if "total_cap" in hard else D("Infinity")
    baseline = calculate(req, [dict(l) for l in lines], ship)
    rate = 1 - margin_rate(req["margin"])
    offers = []
    for group, line in zip(groups, baseline["lines"]):
        extra = line["total_cost"] - line["chosen"]["total"]
        n = line["quantity"]
        options = []
        for o in group:
            unit = max(
                ((o["total"] + extra) / n / rate).quantize(
                    CENT, rounding=ROUND_CEILING
                ),
                D(req["conditions"].get("offer", "0")),
            )
            options.append((o, unit))
        offers.append((options, n))

    def solve(days, enforce):
        states = {frozenset(): [(D(0), D(0), [])]}
        for options, n in offers:
            new = {}
            for factory_set, front in states.items():
                for o, unit in options:
                    if o["days"] > days or (enforce and unit > cap):
                        continue
                    vendors = (
                        factory_set | {limits.canonical(o["name"])}
                        if count < len(groups)
                        else factory_set
                    )
                    if len(vendors) > count:
                        continue
                    for cost, revenue, picks in front:
                        c = cost + o["total"]
                        r = revenue + n * unit
                        if enforce and r > budget:
                            continue
                        bucket = new.setdefault(vendors, [])
                        if any(x <= c and y <= r for x, y, _ in bucket):
                            continue
                        bucket[:] = [
                            item for item in bucket if item[0] < c or item[1] < r
                        ]
                        bucket.append((c, r, picks + [o]))
                        if len(new) > 10000 or len(bucket) > 1024:
                            raise ValueError("候选组合过多，请缩小供应商范围。")
            states = new
        return min(
            (item for front in states.values() for item in front),
            key=lambda x: x[:2],
            default=None,
        )

    frontier = []
    bounds = sorted({o["days"] for g in groups for o in g})
    for days in bounds:
        best = solve(days, True)
        if best and (not frontier or best[0] < frontier[-1][0]):
            frontier.append((*best, days))
    options = []

    def row(picks, label, reason=""):
        s = calculate(
            dict(req, priority=label),
            [dict(l, chosen=p) for l, p in zip(lines, picks)],
            ship,
        )
        unit = max(l["unit_price"] for l in s["lines"])
        options.append(
            dict(
                priority=label,
                names=list(dict.fromkeys(p["name"] for p in picks)),
                days=max(p["days"] for p in picks),
                mode=(ship or {}).get("mode"),
                elapsed=max(p["days"] for p in picks) + ((ship or {}).get("days") or 0),
                total=s["total_price"],
                cost=s["total_cost"],
                unit=unit,
                reason=reason,
                unit_gap=max(D(0), unit - cap),
                total_gap=max(D(0), s["total_price"] - budget),
            )
        )
        return s

    if not frontier:
        base = solve(bounds[-1], False)
        if not base:
            raise ValueError("在指定的供应商数量上限内无法配齐商品，请调整工厂范围。")
        row(base[2], "cost", "超出预算")
        exc = ValueError(
            "预算与毛利要求冲突，已暂停报价。请核对上限、采购数量或毛利率后重新测算。"
        )
        exc.alternatives = options
        raise exc
    return frontier, row


def joint_plans(req, lines, run):
    """Expand allowed routes only. Re-plan on infeasibility and compare all non-dominated points."""
    choices = []
    routes = []
    failed = []
    for i, mode in enumerate(req["modes"] or [None]):

        def evaluate(step):
            ship = shipping(lines, req, mode) if mode else None
            frontier, row = candidates(req, lines, ship)
            transit = (ship or {}).get("days") or 0
            for entry in frontier:
                choices.append(
                    (
                        entry[0]
                        + (
                            sum(
                                ship[k]
                                for k in ("freight", "packing", "origin", "insurance")
                            )
                            if ship
                            else 0
                        ),
                        entry[3] + transit,
                        entry,
                        row,
                        ship,
                    )
                )
            step["detail"] = f"{mode or '仅商品'} · {len(frontier)} 个可行折中点"

        tool = "freight" if not i else ("compare_transport" if choices else "replan")
        try:
            if mode:
                run(
                    tool,
                    {
                        "CIF": "测算海运到港",
                        "FOB": "测算买方订舱",
                        "AIR": "改查空运" if tool == "replan" else "测算空运到机场",
                    }[mode],
                    evaluate,
                )
            else:
                evaluate({})
            routes.append(dict(mode=mode, feasible=True))
        except ValueError as exc:
            routes.append(dict(mode=mode, feasible=False, reason=str(exc)))
            failed.append(exc)
    if not choices:
        raise next((e for e in failed if hasattr(e, "alternatives")), failed[0])

    def optimize(step):
        cheap = min(choices, key=lambda x: x[:2])
        fast = min(choices, key=lambda x: (x[1], x[0]))
        production = min(choices, key=lambda x: (x[2][3], x[0]))
        points = []
        for x in sorted(choices, key=lambda x: (x[1], x[0])):
            if not points or points[-1][0] > x[0]:
                points.append(x)

        def balance(x):
            return ((x[0] - cheap[0]) / (fast[0] - cheap[0] or 1)) ** 2 + (
                D(x[1] - fast[1]) / (cheap[1] - fast[1] or 1)
            ) ** 2

        fastest = (
            fast if req["conditions"].get("objective") == "arrival" else production
        )
        plans = {
            "cost": cheap,
            "fastest": fastest,
            "balanced": min(points, key=balance),
        }
        sheets = {}
        options = []
        for label, entry in plans.items():
            s = entry[3](entry[2][2], label)
            limits.check(s)
            sheets[label] = s
            options.append(
                dict(
                    priority=label,
                    names=list(dict.fromkeys(p["name"] for p in entry[2][2])),
                    days=entry[2][3],
                    elapsed=entry[1],
                    mode=(entry[4] or {}).get("mode"),
                    total=s["total_price"],
                    cost=s["total_cost"],
                    unit=max(l["unit_price"] for l in s["lines"]),
                    reason="",
                    unit_gap=0,
                    total_gap=0,
                )
            )
        selected = sheets[req["priority"]]
        selected["alternatives"] = options
        selected["routes"] = routes
        selected["frontier"] = [
            dict(
                mode=(ship or {}).get("mode"),
                elapsed=d,
                days=e[3],
                goods=e[0],
                cost=c,
                total=e[1],
                names=list(dict.fromkeys(p["name"] for p in e[2])),
            )
            for c, d, e, _, ship in points
        ]
        step["detail"] = f"比较 {len(routes)} 条路径 · {len(points)} 个成本与时间折中点"
        return selected

    return run("price", "联合优化与预算校验", optimize)


def execute(db, req, run):
    lines = run("lookup", "匹配目录与规格", lambda step: lookup(db, req))
    for source in req["sources"]:
        title = "检索已核实报价" if source == "verified" else "查询演示工厂阶梯价"
        run(
            source,
            title,
            lambda step: step.update(
                detail=f"{add_offers(db, lines, req, source == 'verified')} 条候选"
            ),
        )
    try:
        run("rank", "核对供应商与期限", lambda step: select(lines, req))
        sheet = joint_plans(req, lines, run)
    except ValueError as exc:
        if req.get("tiers") or (
            len(lines) == 1
            and lines[0]["options"]
            and not terms.matches(terms.LOCK_QTY, req.get("original", ""))
            and all(o["moq"] > lines[0]["quantity"] for o in lines[0]["options"])
        ):
            exc.suggestions = run(
                "explore",
                "原方案不可行，检查可选数量",
                lambda step: explore(db, lines[0], req, step),
            )
        raise
    if req.get("tiers"):
        sheet["suggestions"] = run(
            "explore",
            "按要求对比更高数量阶梯",
            lambda step: explore(db, lines[0], req, step),
        )
    run("validate", "复核供货条件和金额", lambda s: validate(sheet))
    sheet["draft"] = run("draft", "生成英文报价草稿", lambda s: draft(sheet))
    return sheet


def explore(db, line, req, step):
    """Read-only bounded branch. Keep all non-quantity constraints and never auto-apply."""
    sizes = sorted({500, 1000, *[o["moq"] for o in line["options"]]})
    choices = []

    def direct(tool, title, fn):
        return fn({})

    for qty in [v for v in sizes if v > line["quantity"]][:5]:
        trial = dict(req, items=[dict(req["items"][0], quantity=qty)], tiers=False)
        lines = lookup(db, trial)
        for source in trial["sources"]:
            add_offers(db, lines, trial, source == "verified")
        try:
            select(lines, trial)
            sheet = validate(joint_plans(trial, lines, direct))
        except ValueError:
            continue
        choices.append(
            dict(
                quantity=qty,
                unit=sheet["lines"][0]["unit_price"],
                total=sheet["total_price"],
            )
        )
    step["detail"] = f"{len(choices)} 个可行数量 · 仅供参考，等待客户确认"
    return choices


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


def simulate(body):
    key = positive(body["parent"])
    with storage.connect() as db:
        task = get(db, key)
        delta = body.get("message")
        if not isinstance(delta, str) or not 1 <= len(delta) <= 400:
            raise ValueError("请输入要模拟的变更。")
        text = negotiation.amend(task["message"], delta)
        req = requirements(dict(message=text, source=task["source"]))
        plan(dict(message=text), req, {})
        sheet = execute(db, req, lambda tool, title, fn: fn({}))
        return dict(
            message=text, alternatives=sheet["alternatives"], total=sheet["total_price"]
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
        parent = None
        raw = body
        body = negotiation.parse(raw)
        parent = body["parent"]
        if body["restore"]:
            if not parent or body["amend"]:
                raise ValueError("请从最新版本恢复一个历史草稿。")
            with storage.connect() as db:
                f = workflow.editable(db, parent)
                previous = get(db, body["restore"])
            if f["root"] != previous["flow"]["root"] or parent == body["restore"]:
                raise ValueError("仅可恢复本系列的历史版本。")
            task["change"] = "恢复 V" + str(previous["flow"]["version"]) + " · 重新核价"
            task["message"] = body["message"] = previous["message"]
            body["source"] = previous["source"]
        elif body["amend"]:
            if not parent:
                raise ValueError("请先选择要修改的报价版本。")
            with storage.connect() as db:
                previous = get(db, parent)
            body["source"] = previous["source"]
            if (
                re.search(r"取消|解除|删除", body["message"])
                and not body["acknowledge"]
            ):
                raise ValueError("移除限制需要明确确认，请核对预算和审批权限。")
            task["change"] = body["message"]
            task["message"] = body["message"] = negotiation.amend(
                previous["message"], body["message"]
            )
        task["source"] = body["source"]
        task["evidence"] = negotiation.evidence(body["message"])
        req = run("extract", "解析采购条件", lambda s: requirements(body))
        task["source"] = req["source"]
        task["request"] = req
        req["original"] = body["message"]
        task["review_required"] = bool(req["conditions"]["limits"])
        steps[0]["detail"] = (
            f"{len(req['items'])} 款商品 · {len(task['evidence'])} 段原文"
        )
        task["limits"] = req["conditions"]["limits"]
        run("plan", "规划比价与运输步骤", lambda s: plan(body, req, s))
        task["review_required"] |= bool(steps[1].get("discarded"))
        with storage.connect() as db:
            db.execute("BEGIN")
            sheet = execute(db, req, run)
        task.update(status="ready", sheet=sheet, request=req, source=req["source"])
    except ValueError as exc:
        if not steps and raw.get("parent"):
            raise
        task.update(status="clarify", question=str(exc))
        task["alternatives"] = getattr(exc, "alternatives", [])
        task["suggestions"] = getattr(exc, "suggestions", [])
        if steps:
            run("clarify", "暂停并请求补充", lambda s: s.update(detail=task["question"]))
    task.update(
        ms=round((perf_counter() - started) * 1000, 2),
        tokens=sum(s.get("tokens") or 0 for s in steps),
    )
    with storage.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        return workflow.insert(db, task, parent)


def get(db, key):
    row = db.execute("SELECT * FROM tasks WHERE id=?", (positive(key),)).fetchone()
    if not row:
        raise ValueError("找不到该任务。")
    stored = json.loads(row["data"])
    return dict(
        stored,
        id=row["id"],
        created=row["created"],
        confirmed=row["confirmed"],
        flow=workflow.family(db, key),
    )


def confirm(body):
    with storage.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        task = get(db, body.get("id"))
        if task["status"] != "ready":
            raise ValueError("请先补充采购条件。")
        if not task["confirmed"]:
            if (
                any(step.get("discarded") for step in task["steps"])
                and body.get("reviewed") is not True
            ):
                raise ValueError("模型字段和原文不一致，请核对条件后确认。")
            family = workflow.editable(db, task["id"])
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
            if family["client"]:
                import crm

                crm.add_event(
                    db,
                    family["client"],
                    f"更新采购报价 VT-{task['id']:05d} · V{family['version']}",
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
