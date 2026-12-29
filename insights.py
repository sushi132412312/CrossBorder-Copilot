"""Bounded sales analysis. Model output only selects a report, never SQL."""

import json
import re
from datetime import date

import storage
from agent import choose
from copilot import ROOT, model_available
from crm import MARKETS, month_start

REPORTS = {
    "summary": "区间合计",
    "repeat_rate": "复购率",
    "markets": "市场销售额排行",
    "profit": "市场毛利润排行",
    "products": "商品销售额排行",
    "low_margin": "高销售额、低毛利商品",
    "repeat": "复购跟进优先级",
    "trend": "月度销售趋势",
    "customers": "客户贡献排行",
}

# English and Chinese region names from Intl.DisplayNames. Recognize non-catalog
# markets too, so that a missing market does not silently become global revenue.
REGIONS = json.loads((ROOT / "data/market_names.json").read_text(encoding="utf8"))
REGIONS.update(
    {
        "USA": "美国",
        "US": "美国",
        "U.S.": "美国",
        "UK": "英国",
        "U.K.": "英国",
        "Britain": "英国",
        "Hong Kong": "香港",
        "UAE": "阿联酋",
        "Turkey": "土耳其",
    }
)
ALIASES = {k.lower(): v for k, v in REGIONS.items()}
ALIASES.update({v: v for v in REGIONS.values()})
ALIASES.update(
    {
        "澳洲": "澳大利亚",
        "新西兰": "新西兰",
        "欧洲": "欧洲",
        "北美": "北美",
        "亚洲": "亚洲",
    }
)
REGION_RE = re.compile(
    "|".join(
        r"(?<![a-z])" + re.escape(k) + r"(?![a-z])" if k.isascii() else re.escape(k)
        for k in sorted(ALIASES, key=len, reverse=True)
    ),
    re.I,
)


def market_filter(text, selected):
    hits = {
        ALIASES[m[0].lower()]
        for m in REGION_RE.finditer(text)
        if m[0] != "us" or re.search(r"\b(?:in|for|the)\s+$", text[: m.start()], re.I)
    }
    if len(hits) > 1:
        raise ValueError("每次只能筛选一个市场。")
    market = next(iter(hits), selected or "")
    if market and market not in MARKETS:
        raise ValueError("该市场没有演示数据，请从市场列表选择。")
    return market


def decision(data, text, choices, instruction, baseline):
    if data.get("use_model") is not True or not model_available() or not text:
        return baseline, "规则", None
    try:
        plan, usage = choose(text, list(choices), instruction)
        return plan, "模型", usage.get("total_tokens")
    except (ValueError, TypeError, KeyError, IndexError, OSError, AttributeError):
        return baseline, "规则回退", None


def period(data, text):
    spans = re.findall(
        r"(\d+|[一二两三四五六七八九十]+)\s*(?:个?月|months?)", text, re.IGNORECASE
    )
    if re.search(r"本月|这个月|this month", text, re.I):
        spans.append("1")
    spans.extend(
        {"one": "1", "three": "3", "six": "6", "twelve": "12"}.get(n, "unsupported")
        for n in re.findall(
            r"\b(one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)\s+months?\b",
            text.lower(),
        )
    )
    value = spans[0] if spans else str(data.get("months", 12))
    value = {"一": "1", "三": "3", "六": "6", "十二": "12"}.get(value, value)
    # A named calendar month must never be interpreted as a rolling window.
    qualified = re.sub(
        r"(?:近|过去|前|最近)\s*(?:\d+|[一二两三四五六七八九十]+)\s*月", "", text
    )
    if (
        len(spans) > 1
        or value not in ("1", "3", "6", "12")
        or re.search(
            r"上个月|年|上月|昨天|今天|季度|本周|上周|下月|下个月|(?:\d+|[一二两三四五六七八九十]+)\s*(?:天|周|日|月|days?|weeks?)|20\d\d\b|last month|year|yesterday|today|quarter|\b(?:January|February|March|April|May|June|July|August|September|October|November|December)\b",
            qualified,
            re.IGNORECASE,
        )
    ):
        raise ValueError("支持含本月的近 1、3、6 或 12 个自然月。")
    return int(value)


def metric(row):
    revenue = row["revenue"]
    gp = revenue - row["cost"]
    return {
        **dict(row),
        "gross": gp,
        "margin": round(100 * gp / revenue, 2) if revenue else None,
    }


def portfolio(db, start, end, market):
    # Monetary values are integer cents. Only these fixed groupings are possible.
    where = "s.day BETWEEN ? AND ?"
    values = [start, end]
    if market:
        where += " AND s.market=?"
        values.append(market)

    def group(column):
        source = "sales"
        if column == "s.sku":
            source = """(SELECT s.client,s.market,s.day,coalesce(i.sku,s.sku) sku,
                coalesce(i.qty,s.qty) qty,coalesce(i.revenue,s.revenue) revenue,
                coalesce(i.cost,s.cost) cost FROM sales s LEFT JOIN sale_items i ON i.sale=s.id)"""
        sql = f"""SELECT {column} label, count(*) orders, sum(s.revenue) revenue,
            sum(s.cost) cost, count(distinct s.client) buyers, sum(s.qty) qty,
            max(s.day) last_day FROM {source} s WHERE {where}
            GROUP BY label ORDER BY revenue DESC, label"""
        return [metric(r) for r in db.execute(sql, values)]

    totals = group("'all'")
    total = (
        totals[0]
        if totals
        else dict(orders=0, buyers=0, revenue=0, cost=0, gross=0, margin=None, qty=0)
    )
    customers = group("s.client")
    buyers = {r["id"]: r["name"] for r in db.execute("SELECT id,name FROM clients")}
    for r in customers:
        r["id"] = r["label"]
        r["label"] = buyers[r["id"]]
        r["days"] = (date.fromisoformat(end) - date.fromisoformat(r["last_day"])).days
        r["rfm"] = sum(
            [
                1 + sum(r["days"] <= x for x in (15, 30, 60, 90)),
                1 + sum(r["orders"] >= x for x in (2, 3, 5, 8)),
                1
                + sum(r["revenue"] >= x for x in (1000000, 2500000, 5000000, 10000000)),
            ]
        )
    return {
        "summary": total,
        "markets": group("s.market"),
        "products": group("s.sku"),
        "trend": sorted(group("substr(s.day,1,7)"), key=lambda r: r["label"]),
        "customers": customers,
    }


def report(data):
    text = str(data.get("question") or "").strip()
    if len(text) > 400:
        raise ValueError("请将问题缩短到 400 字以内。")
    months = period(data, text)
    market = market_filter(text, data.get("market"))
    if re.search(r"DEMO[- ]?\d+|同比|环比|增长率|对比|比较|%|％", text, re.I):
        raise ValueError("暂不支持指定 SKU、跨期比较或自定义比例筛选，请选择示例报表。")
    today = date.today()
    start = month_start(today, months - 1).isoformat()
    end = today.isoformat()
    patterns = [
        (
            "repeat_rate",
            r"复购率|回购率|repeat (?:purchase|buyer|customer) rate|repurchase rate",
        ),
        ("repeat", r"复购|回购|rfm|retention|repeat|跟进"),
        (
            "low_margin",
            r"低毛利|毛利率低|利润率低|(?:毛利|利润).{0,5}(?<!最)低|low margin|thin margin",
        ),
        ("trend", r"趋势|走势|每月|逐月|按月|trend|monthly"),
        (
            "summary",
            r"合计|总计|一共|总共|总销售额|销售总额|销售额总和|总毛利|总销量|客单价|average order value",
        ),
        ("customers", r"客户|买家|buyer|customer"),
        ("products", r"商品|哪款|产品|sku|product|rug"),
        ("profit", r"利润|毛利|profit|margin"),
        (
            "markets",
            r"市场|国家|销售额|销售收入|营收|销量|销售量|订单数|订单量|order count|units sold|market|country|revenue|sales",
        ),
    ]
    match = next(
        (k for k, regex in patterns if re.search(regex, text, re.IGNORECASE)), None
    )
    if match in ("markets", "profit") and not re.search(
        r"排行|排名|比较|市场|国家|哪个|哪国|最高|最低|最多|最少|country|markets?|rank|top|highest|lowest",
        text,
        re.I,
    ):
        match = "summary"
    if text and re.search(
        r"预测|天气|库存|转化率|净利润|退款|forecast|inventory|drop table|delete from|;|--",
        text,
        re.IGNORECASE,
    ):
        raise ValueError("演示账本仅支持销售、毛利、市场、商品、客户与月度趋势分析。")
    predicted, engine, tokens = decision(
        data,
        text,
        [*REPORTS, "unsupported"],
        "Select a report, or unsupported for unrelated questions. " + str(REPORTS),
        match or "unsupported",
    )
    plan = (match or predicted) if text else data.get("report", "markets")
    if plan not in REPORTS:
        raise ValueError("请问销售额、毛利、市场、商品排行、客户贡献、复购或月度趋势。")
    if text and match and match != predicted and engine == "模型":
        engine = "模型 + 明确条件校正"
    with storage.connect() as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        book = portfolio(db, start, end, market)
    sort_key = "revenue"
    title = REPORTS[plan]
    total = book["summary"]
    repeaters = sum(r["orders"] >= 2 for r in book["customers"])
    total.update(
        repeaters=repeaters,
        repeat_rate=round(100 * repeaters / total["buyers"], 2)
        if total["buyers"]
        else None,
        average_order=round(total["revenue"] / total["orders"])
        if total["orders"]
        else None,
    )
    if plan in ("summary", "repeat_rate"):
        rows = [{**total, "label": market or "全部市场"}] if total["orders"] else []
    elif plan in ("profit", "markets", "products", "customers"):
        rows = book["markets" if plan == "profit" else plan]
        if re.search(r"利润率|毛利率|margin", text, re.I):
            sort_key = "margin"
        elif plan == "profit" or re.search(r"毛利|利润|profit", text, re.I):
            sort_key = "gross"
        elif re.search(r"订单数|订单量|order count", text, re.I):
            sort_key = "orders"
        elif re.search(
            r"销量|销售量|units sold|sales volume|quantity sold", text, re.I
        ):
            sort_key = "qty"
        ascending = bool(re.search(r"最低|最少|lowest|fewest", text, re.I))
        if sort_key != "revenue" or ascending:
            group = {"products": "商品", "customers": "客户"}.get(plan, "市场")
            metric_name = {
                "gross": "毛利润",
                "margin": "毛利率",
                "orders": "订单数",
                "qty": "销量",
                "revenue": "销售额",
            }[sort_key]
            title = group + metric_name + "排行" + ("（升序）" if ascending else "")
        rows = sorted(rows, key=lambda x: x[sort_key], reverse=not ascending)
    elif plan == "repeat":
        rows = sorted(
            [r for r in book["customers"] if r["orders"] >= 2],
            key=lambda x: (-x["rfm"], -x["revenue"]),
        )
    elif plan == "low_margin":
        rows = [r for r in book["products"] if 4 * r["gross"] < r["revenue"]]
    else:
        rows = book[plan]
    return dict(
        months=months,
        start=start,
        end=end,
        market=market,
        plan=plan,
        title=title,
        sort_key=sort_key,
        rows=rows[:12] if plan == "trend" else rows[:10],
        summary=book["summary"],
        trend=book["trend"],
        markets=book["markets"],
        engine=engine,
        tokens=tokens,
    )
