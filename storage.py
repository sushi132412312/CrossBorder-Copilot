"""SQLite persistence for the local, single-operator workspace."""

import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from business import product_view, quote_sheet
from copilot import CATALOG, positive
from local_model import LOCAL

DB = LOCAL / "workspace.sqlite3"


def encode(data):
    return json.dumps(data, ensure_ascii=False, default=str, allow_nan=False)


@contextmanager
def connect():
    DB.parent.mkdir(exist_ok=True, parents=True)
    db = sqlite3.connect(DB, timeout=8)
    db.row_factory = sqlite3.Row
    try:
        with db:
            yield db
    finally:
        db.close()


def init():
    from crm import init as init_crm
    from documents import init as init_documents
    import workflow

    with connect() as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS products(sku TEXT PRIMARY KEY, data TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS product_images(sku TEXT PRIMARY KEY, image BLOB NOT NULL);
            CREATE TABLE IF NOT EXISTS threads(id TEXT PRIMARY KEY, title TEXT, state TEXT, version INTEGER);
            CREATE TABLE IF NOT EXISTS turns(id INTEGER PRIMARY KEY, thread TEXT, message TEXT, reply TEXT,
                created TEXT DEFAULT (datetime('now','localtime')));
            CREATE INDEX IF NOT EXISTS thread_turns ON turns(thread, id);
            CREATE TABLE IF NOT EXISTS quotes(id INTEGER PRIMARY KEY, data TEXT, created TEXT, expiry TEXT);
            CREATE TABLE IF NOT EXISTS tasks(id INTEGER PRIMARY KEY, data TEXT NOT NULL,
                created TEXT DEFAULT (datetime('now','localtime')),confirmed TEXT);
        """)
        db.executemany(
            "INSERT OR IGNORE INTO products VALUES(?,?)",
            [(p["sku"], encode(p)) for p in CATALOG["products"]],
        )
        workflow.init(db)
        init_crm(db)
        init_documents(db)


def catalog():
    with connect() as db:
        return [
            product_view(json.loads(r[0]))
            for r in db.execute("SELECT data FROM products ORDER BY sku")
        ]


def product(db, sku):
    row = db.execute("SELECT data FROM products WHERE sku=?", (sku,)).fetchone()
    if not row:
        raise ValueError("未找到商品。")
    return product_view(json.loads(row[0]))


def update(data):
    moq = positive(data.get("moq"))
    cost = data.get("unit_cost")
    if cost not in ("", None):
        try:
            value = Decimal(str(cost))
        except InvalidOperation:
            raise ValueError("请输入有效成本。") from None
        if (
            not value.is_finite()
            or not Decimal("0.01") <= value <= 999999
            or value.as_tuple().exponent < -2
        ):
            raise ValueError("成本应为 0.01 到 999999 美元，最多两位小数。")
        cost = f"{value:.2f}"
    else:
        cost = None
    with connect() as db:
        p = product(db, data["sku"])
        p.update(moq=moq, unit_cost=cost)
        db.execute("UPDATE products SET data=? WHERE sku=?", (encode(p), p["sku"]))
        return p


def sessions():
    with connect() as db:
        return [
            dict(r)
            for r in db.execute("""
            SELECT t.id,t.title,t.version, MAX(m.id) AS last_id, MAX(m.created) AS updated
            FROM threads t JOIN turns m ON t.id=m.thread GROUP BY t.id ORDER BY last_id DESC
        """)
        ]


def history(key):
    with connect() as db:
        return [
            {"message": r[0], "reply": json.loads(r[1]), "created": r[2]}
            for r in db.execute(
                "SELECT message,reply,created FROM turns WHERE thread=? ORDER BY id",
                (key,),
            )
        ]


def chat(body, knowledge):
    from agent import respond

    key = body.get("thread")
    original = {}
    version = 0
    if key:
        with connect() as db:
            row = db.execute(
                "SELECT state,version FROM threads WHERE id=?", (key,)
            ).fetchone()
            if not row:
                raise ValueError("会话不存在。")
            original, version = json.loads(row[0]), row[1]
    else:
        key = uuid.uuid4().hex
    result, state = respond(body, original, catalog(), knowledge)
    result.update(thread=key, version=version + 1)
    with connect() as db:
        if version:
            changed = db.execute(
                "UPDATE threads SET state=?,version=version+1 WHERE id=? AND version=?",
                (encode(state), key, version),
            )
            if not changed.rowcount:
                raise ValueError("此会话刚刚已更新，请重新打开再发送。")
        else:
            db.execute(
                "INSERT INTO threads VALUES(?,?,?,1)",
                (key, body["message"][:40], encode(state)),
            )
        db.execute(
            "INSERT INTO turns(thread,message,reply) VALUES(?,?,?)",
            (key, body["message"], encode(result)),
        )
    return result


def price(data, save=False):
    with connect() as db:
        if save:
            db.execute("BEGIN IMMEDIATE")
        p = product(db, data["sku"])
        sheet = quote_sheet(
            p,
            data["quantity"],
            data["factory"],
            data["margin_pct"],
            data.get("deadline"),
        )
        if not save:
            return sheet
        sheet["constraints"] = {
            k: data.get(k) is True for k in ("fixed_days", "fixed_qty")
        }
        if str(sheet["unit_price"]) != data.get("expected_price") or str(
            sheet["total_cost"]
        ) != data.get("expected_cost"):
            raise ValueError("商品数据已变化，请重新计算并确认金额。")
        today = date.today()
        key = db.execute(
            "INSERT INTO quotes(data,created,expiry) VALUES(?,?,?)",
            (encode(sheet), today.isoformat(), (today + timedelta(days=7)).isoformat()),
        ).lastrowid
        return {"id": key}


def quotes(key=None):
    with connect() as db:
        sql = "SELECT * FROM quotes " + ("WHERE id=?" if key else "ORDER BY id DESC")
        return [
            {
                **json.loads(r["data"]),
                "id": r["id"],
                "created": r["created"],
                "expiry": r["expiry"],
            }
            for r in db.execute(sql, (key,) if key else ())
        ]
