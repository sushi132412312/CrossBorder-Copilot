"""Preview, revalidate and commit selected source records."""

import base64
import hashlib
import json
import re
from decimal import Decimal

import storage
from copilot import positive
from document_readers import excel, pdf


def init(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS imports(
            id INTEGER PRIMARY KEY, kind TEXT NOT NULL, filename TEXT NOT NULL,
            created TEXT DEFAULT (datetime('now','localtime'))
        );
        CREATE TABLE IF NOT EXISTS evidence(
            id INTEGER PRIMARY KEY, batch INTEGER REFERENCES imports(id),
            identity TEXT NOT NULL UNIQUE, payload TEXT NOT NULL
        );
    """)


def digest(value):
    return hashlib.sha256(storage.encode(value).encode()).hexdigest()


def read(body):
    kind, name, content = (body.get(k) for k in ("kind", "name", "content"))
    if (
        kind not in ("products", "offers", "notes")
        or not isinstance(name, str)
        or not re.fullmatch(r"[^\\/\x00-\x1f]{1,120}", name)
    ):
        raise ValueError("请检查文件名和文档类型。")
    suffix = ".xlsx" if kind == "products" else ".pdf"
    if not name.lower().endswith(suffix) or not isinstance(content, str):
        raise ValueError("请选择 " + suffix + " 文件。")
    try:
        blob = base64.b64decode(content, validate=True)
    except ValueError:
        raise ValueError("文件编码无效。") from None
    if not 0 < len(blob) <= 3 * 1024**2:
        raise ValueError("单个文件限 3 MB 且不能为空。")
    try:
        rows = excel(blob) if kind == "products" else pdf(blob, kind)
    except ValueError as exc:
        if str(exc).isascii():
            raise ValueError("文档格式无效，请检查文件。") from None
        raise
    except Exception:
        raise ValueError("无法解析，请检查文件是否损坏或加密。") from None
    return kind, name, rows


def identity(kind, row):
    if kind == "products":
        return "sku:" + row["sku"]
    return digest(
        [
            kind,
            row["text"]
            if kind == "notes"
            else [row[k] for k in ("supplier", "sku", "unit_cost", "moq", "days")],
        ]
    )


def alert(cost, base):
    if base and abs(Decimal(cost) - Decimal(str(base))) >= Decimal(str(base)) * Decimal(
        ".30"
    ):
        return f"较目录成本 {Decimal(cost) / Decimal(str(base)) - 1:+.1%}"


def review(db, kind, rows):
    products = {
        r["sku"]: json.loads(r["data"]) for r in db.execute("SELECT * FROM products")
    }
    seen = set()
    for row in rows:
        if row["errors"]:
            continue
        key = identity(kind, row)
        p = products.get(row.get("sku"))
        if key in seen:
            row["errors"].append("文件内重复记录")
        elif kind == "products" and p:
            row["errors"].append("SKU 已存在，请到商品目录核对")
        elif db.execute("SELECT 1 FROM evidence WHERE identity=?", (key,)).fetchone():
            row["errors"].append("已导入相同内容")
        elif kind == "offers":
            row["base"] = p and p["unit_cost"]
            row["warning"] = (
                alert(row["unit_cost"], row["base"])
                if row["base"]
                else "无目录基准价，请核实 SKU 与单价"
            )
        seen.add(key)


def preview(body):
    kind, name, rows = read(body)
    with storage.connect() as db:
        review(db, kind, rows)
    return dict(rows=rows, expected=digest([kind, name, rows]))


def commit(body):
    kind, name, rows = read(body)
    selected = str(body.get("selected", ""))
    if not re.fullmatch(r"[0-9]{1,3}(?:,[0-9]{1,3}){0,499}", selected):
        raise ValueError("请勾选要导入的有效记录。")
    indices = sorted(set(map(int, selected.split(","))))
    with storage.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        review(db, kind, rows)
        if digest([kind, name, rows]) != body.get("expected"):
            raise ValueError("文件或目录已变化，请重新预览。")
        if indices[-1] >= len(rows) or any(rows[i]["errors"] for i in indices):
            raise ValueError("选中记录存在错误，请重新核对。")
        batch = db.execute(
            "INSERT INTO imports(kind,filename) VALUES(?,?)", (kind, name)
        ).lastrowid
        for i in indices:
            row = rows[i]
            if kind == "products":
                product = {
                    k: v for k, v in row.items() if k not in ("location", "errors")
                }
                db.execute(
                    "INSERT INTO products VALUES(?,?)",
                    (row["sku"], storage.encode(product)),
                )
            db.execute(
                "INSERT INTO evidence(batch,identity,payload) VALUES(?,?,?)",
                (batch, identity(kind, row), storage.encode(row)),
            )
    return dict(count=len(indices), batch=batch)


def records(kind=None):
    with storage.connect() as db:
        return [
            dict(
                json.loads(r["payload"]),
                source=r["filename"],
                id=r["id"],
                kind=r["kind"],
                created=r["created"],
            )
            for r in db.execute(
                """SELECT e.id,e.payload,i.filename,i.kind,i.created
                 FROM evidence e JOIN imports i ON e.batch=i.id
                 WHERE ? IS NULL OR i.kind=? ORDER BY e.id DESC""",
                (kind, kind),
            )
        ]


def history():
    with storage.connect() as db:
        batches = [
            dict(r)
            for r in db.execute("""SELECT i.*,count(*) AS count FROM imports i
            JOIN evidence e ON e.batch=i.id GROUP BY i.id ORDER BY i.id DESC LIMIT 30""")
        ]
    return dict(batches=batches, skus=sorted({r["sku"] for r in records("offers")}))


def compare(body):
    qty = positive(body.get("quantity"))
    days = positive(body["days"]) if body.get("days") not in ("", None) else None
    offers = []
    costs = {p["sku"]: p["unit_cost"] for p in storage.catalog()}
    latest = set()
    for r in records("offers"):
        supplier = r["supplier"].casefold()
        if r["sku"] != body.get("sku") or supplier in latest:
            continue
        latest.add(supplier)
        reasons = []
        if qty < r["moq"]:
            reasons.append(f"还差 {r['moq'] - qty} 张")
        if days and r["days"] > days:
            reasons.append(f"超期 {r['days'] - days} 天")
        base = costs.get(r["sku"])
        r.update(
            total=Decimal(r["unit_cost"]) * qty,
            reasons=reasons,
            warning=alert(r["unit_cost"], base) if base else "无目录基准价",
        )
        offers.append(r)
    return sorted(offers, key=lambda r: (bool(r["reasons"]), r["total"], r["days"]))


def passages():
    result = []
    for r in records():
        if r["kind"] == "notes":
            title = r["source"]
            text = r["text"]
        elif r["kind"] == "products":
            title = r["sku"] + " · 商品导入记录"
            text = f"{r['color']} {r['material']} rug · {r['size']['width_cm']} × {r['size']['length_cm']} cm。导入时 MOQ {r['moq']} 张，成本 USD {r['unit_cost']}。最新数值请查商品目录。"
        else:
            title = r["sku"] + " · " + r["supplier"]
            text = f"供应商报价记录，待核实。USD {r['unit_cost']}/张，MOQ {r['moq']} 张，生产交期 {r['days']} 天。"
        result.append(
            dict(
                id=f"D{r['id']}",
                title=title,
                text=text,
                keywords="",
                source=r["source"] + " · " + r["location"] + " · " + r["created"],
                imported=True,
                kind=r["kind"],
            )
        )
    return result
