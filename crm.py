"""Local-only customer records, quotation links and a repeatable demo sales ledger."""

import json
import random
from datetime import date, timedelta
from decimal import Decimal

import storage
import workflow
from copilot import CATALOG, positive

MARKETS = {
    "美国": "United States",
    "英国": "United Kingdom",
    "德国": "Germany",
    "法国": "France",
    "加拿大": "Canada",
    "澳大利亚": "Australia",
    "日本": "Japan",
    "意大利": "Italy",
    "荷兰": "Netherlands",
    "西班牙": "Spain",
}
STAGES = ("新询盘", "已报价", "议价中", "待寄样", "已成交", "已搁置")
STEMS = "Oak Linden Alpine Vista Westwood Northlight Stone Meadow Cedar Horizon Maple Coral Sage River Indigo Amber Tide Olive Summit Willow".split()
SUFFIXES = (
    "Home Interiors Atelier Living Studio Market Designs Loft Trading House".split()
)


def month_start(day, months_back=0):
    year, month = divmod(day.year * 12 + day.month - 1 - months_back, 12)
    return date(year, month + 1, 1)


def init(db):
    db.executescript("""
      CREATE TABLE IF NOT EXISTS clients(
        id INTEGER PRIMARY KEY, name TEXT NOT NULL, market TEXT NOT NULL,
        stage TEXT NOT NULL, due TEXT, updated TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS activities(
        id INTEGER PRIMARY KEY, client INTEGER NOT NULL, entry TEXT NOT NULL,
        created TEXT DEFAULT (datetime('now','localtime')));
      CREATE TABLE IF NOT EXISTS quote_clients(
        quote INTEGER PRIMARY KEY, client INTEGER NOT NULL);
      CREATE TABLE IF NOT EXISTS sales(
        id INTEGER PRIMARY KEY, client INTEGER NOT NULL, market TEXT NOT NULL,
        sku TEXT NOT NULL, day TEXT NOT NULL, qty INTEGER NOT NULL,
        revenue INTEGER NOT NULL, cost INTEGER NOT NULL, quote INTEGER UNIQUE);
      CREATE INDEX IF NOT EXISTS sales_day ON sales(day, market);
      CREATE INDEX IF NOT EXISTS sales_client ON sales(client);
      CREATE INDEX IF NOT EXISTS activity_client ON activities(client,id);
    """)
    db.execute("BEGIN IMMEDIATE")
    if db.execute("SELECT 1 FROM clients LIMIT 1").fetchone():
        return
    today = date.today()
    rng = random.Random(202612)
    markets = list(MARKETS)
    clients = []
    for i in range(200):
        stage = STAGES[i % 6]
        due = (
            (today + timedelta(days=(i % 21) - 3)).isoformat()
            if i % 6 < 4 and i % 3 != 0
            else None
        )
        name = STEMS[i % 20] + " " + SUFFIXES[i // 20]
        clients.append(
            (
                i + 1,
                name,
                markets[(i * 7 + i // 20) % 10],
                stage,
                due,
                today.isoformat(),
            )
        )
    db.executemany("INSERT INTO clients VALUES(?,?,?,?,?,?)", clients)
    items = [p for p in CATALOG["products"] if p["unit_cost"]]
    orders = []
    for i in range(1000):
        # Past purchases and the current sales opportunity are modeled separately.
        client = (
            i + 1
            if i < 200
            else rng.choices(
                range(1, 201), weights=[3 if n < 50 else 1 for n in range(200)]
            )[0]
        )
        market = clients[client - 1][2]
        p = rng.choice(items)
        start = month_start(today, i % 12)
        end = min(today, month_start(start, -1) - timedelta(days=1))
        day = start + timedelta(days=rng.randint(0, (end - start).days))
        qty = rng.choice([100, 150, 200, 300, 500])
        cost = int(Decimal(str(p["unit_cost"])) * 100)
        pct = (
            rng.randint(15, 21)
            if p["sku"] in ("DEMO-02", "DEMO-03", "DEMO-15")
            else rng.randint(23, 39)
        )
        unit = (cost * 100 + 99 - pct) // (100 - pct)
        orders.append(
            (client, market, p["sku"], day.isoformat(), qty, unit * qty, cost * qty)
        )
    db.executemany(
        "INSERT INTO sales(client,market,sku,day,qty,revenue,cost) VALUES(?,?,?,?,?,?,?)",
        orders,
    )


def add_event(db, key, note):
    db.execute("INSERT INTO activities(client,entry) VALUES(?,?)", (key, note))


def find(db, key):
    row = db.execute("SELECT * FROM clients WHERE id=?", (positive(key),)).fetchone()
    if not row:
        raise ValueError("未找到该客户。")
    return dict(row)


def profile(data):
    name = str(data.get("name") or "").strip()
    note = str(data.get("note") or "").strip()
    stage = data.get("stage", "新询盘")
    market = data.get("market")
    if (
        not name
        or len(name) > 70
        or len(note) > 800
        or market not in MARKETS
        or stage not in STAGES
    ):
        raise ValueError("请核对客户名称、市场、阶段和备注。")
    due = date.fromisoformat(str(data["due"])).isoformat() if data.get("due") else None
    with storage.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        values = (name, market, stage, due, date.today().isoformat())
        if data.get("id"):
            old = find(db, data["id"])
            key = old["id"]
            db.execute(
                "UPDATE clients SET name=?,market=?,stage=?,due=?,updated=? WHERE id=?",
                (*values, key),
            )
            desc = (
                f"跟进 · {stage}"
                if stage == old["stage"]
                else f"{old['stage']} → {stage}"
            )
        else:
            key = db.execute(
                "INSERT INTO clients(name,market,stage,due,updated) VALUES(?,?,?,?,?)",
                values,
            ).lastrowid
            desc = "新建客户 · " + stage
        add_event(db, key, desc + (" · " + note if note else ""))
        return {"id": key}


def directory():
    with storage.connect() as db:
        rows = db.execute("""
            SELECT c.*,coalesce(s.n,0) orders,coalesce(s.total,0) revenue,s.last_day,
              (SELECT MAX(quote) FROM quote_clients WHERE client=c.id) latest_quote
            FROM clients c LEFT JOIN (SELECT client,count(*) n,sum(revenue) total,max(day) last_day
            FROM sales GROUP BY client) s ON c.id=s.client
            ORDER BY c.updated DESC,c.id DESC""")
        people = [dict(r) for r in rows]
        links = [dict(r) for r in db.execute("SELECT * FROM quote_clients")]
        batches = workflow.assignments(db)
        sold = [
            r[0] for r in db.execute("SELECT quote FROM sales WHERE quote IS NOT NULL")
        ]
    return dict(
        clients=people,
        markets=list(MARKETS),
        stages=STAGES,
        links=links,
        batches=batches,
        sold=sold,
        today=date.today().isoformat(),
    )


def details(data):
    key = positive(data["id"])
    with storage.connect() as db:
        p = find(db, key)
        events = [
            dict(row)
            for row in db.execute(
                "SELECT entry,created FROM activities WHERE client=? ORDER BY id DESC",
                (key,),
            )
        ]
        orders = [
            dict(row)
            for row in db.execute(
                "SELECT * FROM sales WHERE client=? ORDER BY day DESC,id DESC", (key,)
            )
        ]
        last = db.execute(
            "SELECT q.* FROM quote_clients l JOIN quotes q ON l.quote=q.id WHERE l.client=? ORDER BY q.id DESC LIMIT 1",
            (key,),
        ).fetchone()
        follow = "Could you share the rug size, preferred material and quantity so we can prepare a quotation?"
        if p["stage"] == "已成交":
            follow = "Thank you for your business. Is there anything else you need for your next project?"
        elif p["stage"] == "待寄样":
            follow = "Could you confirm the sample specifications and delivery destination? We will check the sample fee and timing."
        elif batch := next(
            (
                x
                for x in workflow.assignments(db)
                if x["client"] == key and not x["won"]
            ),
            None,
        ):
            follow = f"I am following up on quotation VT-{batch['id']:05d} for {batch['qty']} rugs. "
            follow += (
                "The quotation has expired. Would you like an update?"
                if batch["expiry"] < date.today().isoformat()
                else "Would you like to review the quantities or production schedule?"
            )
        elif last:
            quote = json.loads(last["data"])
            follow = f"I am following up on quotation VL-{last['id']:05d} for {quote['quantity']} rugs. "
            follow += (
                "The quotation has expired. Would you like an updated offer?"
                if last["expiry"] < date.today().isoformat()
                else "Would a different quantity or production window help meet your budget?"
            )
        return dict(
            events=events,
            orders=orders,
            draft=f"Hello {p['name']} team,\n\n{follow}\n\nBest regards,\nVERALOOM",
        )


def link(data):
    key, quote = positive(data["id"]), positive(data["quote"])
    with storage.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        p = find(db, key)
        row = db.execute("SELECT * FROM quotes WHERE id=?", (quote,)).fetchone()
        if not row:
            raise ValueError("报价不存在。")
        owner = db.execute(
            "SELECT client FROM quote_clients WHERE quote=?", (quote,)
        ).fetchone()
        if owner:
            raise ValueError("该报价已经关联客户。")
        db.execute("INSERT INTO quote_clients VALUES(?,?)", (quote, key))
        if p["stage"] in ("新询盘", "已成交", "已搁置"):
            db.execute(
                "UPDATE clients SET stage='已报价',updated=? WHERE id=?",
                (date.today().isoformat(), key),
            )
        add_event(db, key, f"关联报价 VL-{quote:05d}")
    return {"id": key}


def close_sale(data):
    """Only an explicit simulated win affects sales. Never place an order."""
    key, quote = positive(data["id"]), positive(data["quote"])
    today = date.today().isoformat()
    with storage.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        p = find(db, key)
        row = db.execute(
            "SELECT q.* FROM quote_clients l JOIN quotes q ON q.id=l.quote WHERE l.client=? AND l.quote=?",
            (key, quote),
        ).fetchone()
        if not row or row["expiry"] < today:
            raise ValueError("报价未关联该客户或已过期。")
        if db.execute("SELECT 1 FROM sales WHERE quote=?", (quote,)).fetchone():
            raise ValueError("已记录该报价的模拟成交，不能重复计入。")
        sheet = json.loads(row["data"])
        workflow.check_sale(db, sheet)
        revenue, cost = (
            int(Decimal(str(sheet[k])) * 100) for k in ("total_price", "total_cost")
        )
        if max(cost, revenue) > 10**15:
            raise ValueError("金额超出演示账本范围。")
        db.execute(
            "INSERT INTO sales(client,market,sku,day,qty,revenue,cost,quote) VALUES(?,?,?,?,?,?,?,?)",
            (
                key,
                p["market"],
                sheet["product"]["sku"],
                today,
                sheet["quantity"],
                revenue,
                cost,
                quote,
            ),
        )
        db.execute(
            "UPDATE clients SET stage='已成交',due=NULL,updated=? WHERE id=?",
            (today, key),
        )
        add_event(db, key, f"模拟成交 VL-{quote:05d} · USD {revenue / 100:,.2f}")
    return {"id": key}
