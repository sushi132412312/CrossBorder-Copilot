"""Immutable task revisions. A family can generate one simulated sale, with one line per SKU."""

from datetime import date
from decimal import Decimal
import json

import storage
from copilot import positive


def init(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS revisions(
          task INTEGER PRIMARY KEY, root INTEGER NOT NULL, parent INTEGER,
          version INTEGER NOT NULL, UNIQUE(root,version), UNIQUE(parent));
        INSERT OR IGNORE INTO revisions(task,root,version) SELECT id,id,1 FROM tasks;
        CREATE TABLE IF NOT EXISTS task_clients(
          root INTEGER PRIMARY KEY,client INTEGER NOT NULL,won INTEGER UNIQUE);
        CREATE INDEX IF NOT EXISTS by_customer ON task_clients(client);
        CREATE TABLE IF NOT EXISTS preferences(client INTEGER PRIMARY KEY,data TEXT NOT NULL,revision INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS sale_items(
          sale INTEGER,sku TEXT,qty INTEGER,revenue INTEGER,cost INTEGER,
          PRIMARY KEY(sale,sku));
    """)


def family(db, key):
    row = db.execute(
        """SELECT r.*,l.client,l.won FROM revisions r LEFT JOIN task_clients l ON r.root=l.root WHERE task=?""",
        (positive(key),),
    ).fetchone()
    if not row:
        raise ValueError("采购版本不存在。")
    versions = [
        dict(r)
        for r in db.execute(
            """SELECT r.version,t.id,t.confirmed,t.created,
       json_extract(t.data,'$.status') status,json_extract(t.data,'$.sheet.total_price') total,
       json_extract(t.data,'$.sheet.quantity') qty,json_extract(t.data,'$.sheet.expiry') expiry,
       json_extract(t.data,'$.message') message
       FROM revisions r JOIN tasks t ON t.id=r.task WHERE r.root=? ORDER BY r.version""",
            (row["root"],),
        )
    ]
    active = next((v["id"] for v in reversed(versions) if v["confirmed"]), None)
    return dict(row, versions=versions, latest=versions[-1]["id"], active=active)


def editable(db, key):
    f = family(db, key)
    if f["won"]:
        raise ValueError("已成交，请新建采购任务。")
    if f["latest"] != int(key):
        raise ValueError("已有更新版本，请打开最新版本再修改。")
    return f


def insert(db, task, parent):
    f = editable(db, parent) if parent else None
    key = db.execute(
        "INSERT INTO tasks(data) VALUES(?)", (storage.encode(task),)
    ).lastrowid
    db.execute(
        "INSERT INTO revisions VALUES(?,?,?,?)",
        (key, f["root"] if f else key, parent, f["version"] + 1 if f else 1),
    )
    return dict(task, id=key, flow=family(db, key))


def active(db, key):
    f = family(db, key)
    if f["won"] or f["active"] != key:
        raise ValueError("仅可处理当前已确认且未成交的版本。")
    sheet = json.loads(
        db.execute("SELECT data FROM tasks WHERE id=?", (key,)).fetchone()[0]
    )["sheet"]
    if sheet["expiry"] < date.today().isoformat():
        raise ValueError("报价已过期，请重新测算。")
    return f, sheet


def link(body):
    import crm

    key = positive(body["task"])
    client = positive(body["client"])
    with storage.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        f, sheet = active(db, key)
        check_sale(db, sheet)
        p = crm.find(db, client)
        if f["client"]:
            raise ValueError("该系列已关联客户。")
        db.execute(
            "INSERT INTO task_clients(root,client) VALUES(?,?)", (f["root"], client)
        )
        stage = "已报价" if p["stage"] in ("新询盘", "已搁置", "已成交") else p["stage"]
        db.execute(
            "UPDATE clients SET stage=?,updated=? WHERE id=?",
            (stage, date.today().isoformat(), client),
        )
        crm.add_event(db, client, f"关联采购报价 VT-{key:05d} · V{f['version']}")
    return dict(id=client)


def cents(value):
    n = Decimal(str(value)) * 100
    if n < 0 or n > 10**15 or int(n) != n:
        raise ValueError("金额超出演示账本范围。")
    return int(n)


def risks(db, sheet):
    """Inspect current sources without changing the agreed snapshot."""
    import documents, business, logistics

    problems = []
    lines = sheet.get("lines") or [
        dict(
            product=sheet["product"],
            chosen=sheet["factory"],
            quantity=sheet["quantity"],
        )
    ]
    records = None
    for line in lines:
        old = line["chosen"]
        sku = line["product"]["sku"]
        n = line["quantity"]
        if old.get("source"):
            if records is None:
                records = {
                    "D" + str(r["id"]): r for r in documents.records("offers", db)
                }
            r = records.get(old["id"])
            if not r or r["status"] != "approved":
                problems.append(sku + " 供应商报价已停用、失效或撤回")
            elif (
                r["revision"] != old.get("revision")
                or r["supplier"] != old["name"]
                or r["sku"] != sku
                or Decimal(r["unit_cost"]) != Decimal(str(old["cost"]))
                or r["days"] != old["days"]
                or n < r["moq"]
            ):
                problems.append(sku + " 供应商审核版本或供货条件已变更")
        else:
            p = storage.product(db, sku)
            vendor = next((v for v in business.SUPPLIERS if v["id"] == old["id"]), None)
            now = business.offer(p, vendor, n, None) if vendor else None
            if (
                not now
                or not now["eligible"]
                or now["cost"] != Decimal(str(old["cost"]))
                or now["days"] != old["days"]
                or now["name"] != old["name"]
            ):
                problems.append(sku + " 工厂状态、成本、起订量或交期有变化")
    ship = sheet.get("shipping")
    if sheet.get("lines") and ship and ship["mode"] != "FOB":
        lane = logistics.LANES.get(sheet["conditions"]["lane"])
        kind = "air" if ship["mode"] == "AIR" else "sea"
        if (
            not lane
            or lane[kind + "_days"] != ship["days"]
            or Decimal(lane[kind]) * sheet["quantity"] != Decimal(str(ship["freight"]))
        ):
            problems.append("运价或运输时间已变更")
    return problems


def check_sale(db, sheet):
    issues = risks(db, sheet)
    if issues:
        raise ValueError("，".join(issues) + "。请重新测算并确认新报价。")


def win(body):
    import crm

    key = positive(body["task"])
    client = positive(body["client"])
    today = date.today().isoformat()
    with storage.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        f, sheet = active(db, key)
        if f["client"] != client:
            raise ValueError("请核对报价对应的客户。")
        check_sale(db, sheet)
        p = crm.find(db, client)
        revenue, cost = cents(sheet["total_price"]), cents(sheet["total_cost"])
        items = [
            (
                line["product"]["sku"],
                line["quantity"],
                cents(line["total_price"]),
                cents(line["total_cost"]),
            )
            for line in sheet["lines"]
        ]
        if tuple(map(sum, zip(*(i[1:] for i in items)))) != (
            sheet["quantity"],
            revenue,
            cost,
        ):
            raise ValueError("商品明细合计与订单不符。")
        sale = db.execute(
            """INSERT INTO sales(client,market,sku,day,qty,revenue,cost) VALUES(?,?,?,?,?,?,?)""",
            (
                client,
                p["market"],
                items[0][0] if len(items) == 1 else f"VT-{key:05d}",
                today,
                sheet["quantity"],
                revenue,
                cost,
            ),
        ).lastrowid
        db.executemany(
            "INSERT INTO sale_items VALUES(?,?,?,?,?)", [(sale, *i) for i in items]
        )
        db.execute("UPDATE task_clients SET won=? WHERE root=?", (key, f["root"]))
        db.execute(
            "UPDATE clients SET stage='已成交',due=NULL,updated=? WHERE id=?",
            (today, client),
        )
        crm.add_event(
            db,
            client,
            f"模拟成交 VT-{key:05d} · V{f['version']} · USD {revenue / 100:,.2f}",
        )
    return dict(id=client, sale=sale)


def assignments(db):
    return [
        dict(r)
        for r in db.execute("""SELECT c.client,c.won,r.version,t.id,
        json_extract(t.data,'$.sheet.expiry') expiry,json_extract(t.data,'$.sheet.total_price') total,
        json_extract(t.data,'$.sheet.quantity') qty
        FROM task_clients c JOIN revisions r ON c.root=r.root JOIN tasks t ON t.id=r.task
        WHERE t.confirmed IS NOT NULL AND r.version=(SELECT max(v.version) FROM revisions v JOIN tasks s ON v.task=s.id WHERE v.root=c.root AND s.confirmed IS NOT NULL)
        ORDER BY t.id DESC""")
    ]
