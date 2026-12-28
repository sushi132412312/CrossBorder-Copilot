"""Bounded sales analysis. Model output only selects a report, never SQL."""

import re
from datetime import date

import storage
from agent import choose
from copilot import model_available
from crm import MARKETS, month_start

REPORTS = {
    "markets": "市场销售额排行",
    "profit": "市场毛利润排行",
    "products": "商品销售额排行",
    "low_margin": "高销售额、低毛利商品",
    "repeat": "复购跟进优先级",
    "trend": "月度销售趋势",
    "customers": "客户贡献排行",
}


def decision(data, text, choices, instruction, baseline):
    if data.get("use_model") is not True or not model_available() or not text:
        return baseline, "规则", None
    try:
        plan, usage = choose(text, list(choices), instruction)
        return plan, "模型", usage.get("total_tokens")
    except (ValueError, TypeError, KeyError, IndexError, OSError, AttributeError):
        return baseline, "规则回退", None


def period(data, text):
    match = re.search(
        r"(\d+|[一二两三四五六七八九十]+)\s*(?:个?月|months?)", text, re.IGNORECASE
    )
    value = match.group(1) if match else str(data.get("months", 12))
    if "本月" in text or "this month" in text.lower():
        value = "1"
    value = {"一": "1", "三": "3", "六": "6", "十二": "12"}.get(value, value)
    if value not in ("1", "3", "6", "12") or re.search(
        r"上个月|去年|今年|上月|昨天|今天|季度|本周|上周|下月|下个月|\d+\s*(?:天|周|日|days?|weeks?)|20\d\d年|last month|last year|yesterday|today|quarter",
        text,
        re.IGNORECASE,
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
        sql = f"""SELECT {column} label, count(*) orders, sum(s.revenue) revenue,
            sum(s.cost) cost, count(distinct s.client) buyers, sum(s.qty) qty,
            max(s.day) last_day FROM sales s WHERE {where}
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
    market = data.get("market", "")
    countries = [
        k for k, v in MARKETS.items() if k in text or v.lower() in text.lower()
    ]
    if len(countries) > 1:
        raise ValueError("每次只能筛选一个市场。")
    if countries:
        market = countries[0]
    if market and market not in MARKETS:
        raise ValueError("未知市场。")
    today = date.today()
    start = month_start(today, months - 1).isoformat()
    end = today.isoformat()
    patterns = [
        ("repeat", r"复购|回购|rfm|retention|repeat|跟进"),
        (
            "low_margin",
            r"低毛利|毛利率低|利润率低|毛利.{0,5}低|利润.{0,5}低|low margin|thin margin",
        ),
        ("trend", r"趋势|走势|每月|逐月|按月|trend|monthly"),
        ("customers", r"客户|买家|buyer|customer"),
        ("products", r"商品|哪款|产品|sku|product|rug"),
        ("profit", r"利润|毛利|profit"),
        ("markets", r"市场|国家|销售额|销售收入|营收|market|country|revenue|sales"),
    ]
    match = next(
        (k for k, regex in patterns if re.search(regex, text, re.IGNORECASE)), None
    )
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
        book = portfolio(db, start, end, market)
    if plan == "profit":
        rows = sorted(book["markets"], key=lambda x: -x["gross"])
    elif plan == "repeat":
        rows = sorted(
            [r for r in book["customers"] if r["orders"] >= 2],
            key=lambda x: (-x["rfm"], -x["revenue"]),
        )
    elif plan == "low_margin":
        rows = [r for r in book["products"] if r["margin"] < 25]
    else:
        rows = book[plan]
    return dict(
        months=months,
        start=start,
        end=end,
        market=market,
        plan=plan,
        title=REPORTS[plan],
        rows=rows[:12] if plan == "trend" else rows[:10],
        summary=book["summary"],
        trend=book["trend"],
        markets=book["markets"],
        engine=engine,
        tokens=tokens,
    )
