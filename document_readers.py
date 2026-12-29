"""Local-only document readers. All extracted values are untrusted until reviewed."""

import re
import logistics
import terms
from selling import USD_PRICE, parse_price
from collections import Counter
from decimal import Decimal
from io import BytesIO
from zipfile import ZipFile

from openpyxl import load_workbook
from pypdf import PdfReader

from copilot import COLORS, MATERIALS, parse_rules

SKU = r"[A-Z]{1,12}-[0-9]{1,9}"
HEADERS = {
    "sku": ("sku", "商品编号", "货号"),
    "color": ("color", "colour", "颜色"),
    "material": ("material", "材质"),
    "width": ("widthcm", "宽cm", "宽度cm"),
    "length": ("lengthcm", "长cm", "长度cm"),
    "moq": ("moq", "起订量", "最小起订量"),
    "cost": ("unitcostusd", "单价usd", "成本usd", "单位成本usd"),
}
ALIASES = {label: key for key, labels in HEADERS.items() for label in labels}


def price(value):
    if (
        not re.fullmatch(r"[0-9]{1,6}(?:\.[0-9]{1,2})?", value)
        or not Decimal("0.01") <= Decimal(value) <= 999999
    ):
        raise ValueError("美元单价需在 0.01–999999 之间，最多两位小数")
    return f"{Decimal(value):.2f}"


def integer(value, label, limit=999999999):
    if not re.fullmatch(r"[1-9][0-9]{0,8}", value) or int(value) > limit:
        raise ValueError(f"{label}应为 1–{limit} 的整数")
    return int(value)


def normalize(value, choices, name):
    for code, zh in choices.items():
        if value.lower().replace("gray", "grey") in (code, zh):
            return code
    raise ValueError(f"{name}限 {' / '.join(choices)}")


def product(raw):
    return dict(
        sku=raw["sku"].upper(),
        product_type="rug",
        color=normalize(raw["color"], COLORS, "颜色"),
        material=normalize(raw["material"], MATERIALS, "材质"),
        size=dict(
            width_cm=integer(raw["width"], "宽度", 99999),
            length_cm=integer(raw["length"], "长度", 99999),
        ),
        moq=integer(raw["moq"], "MOQ"),
        unit_cost=price(raw["cost"]),
        lead_time=None,
    )


def excel(blob):
    with ZipFile(BytesIO(blob)) as archive:
        files = archive.infolist()
        if len(files) > 250 or sum(f.file_size for f in files) > 12 * 1024**2:
            raise ValueError("工作簿解压后超过限制，请拆分文件。")
        if any(
            "vbaproject" in f.filename.lower() or "externallinks/" in f.filename.lower()
            for f in files
        ):
            raise ValueError("请移除宏或外部链接后重试。")
    book = load_workbook(
        BytesIO(blob), read_only=True, keep_links=False, data_only=False
    )
    try:
        visible = [s for s in book.worksheets if s.sheet_state == "visible"]
        if len(visible) != 1:
            raise ValueError("请仅保留一张可见商品表。")
        sheet = visible[0]
        if (sheet.max_row or 0) > 510 or (sheet.max_column or 0) > 32:
            raise ValueError("工作表限 510 行、32 列。")
        columns = {}
        rows = []
        for n, cells in enumerate(sheet.iter_rows(max_col=32), 1):
            if n > 510:
                raise ValueError("请拆分工作表。")
            if any(c.data_type in ("f", "e") for c in cells):
                raise ValueError(f"第 {n} 行含公式或错误值，请先粘贴为数值。")
            values = ["" if c.value is None else str(c.value).strip() for c in cells]
            if not any(values):
                continue
            if not columns:
                keys = [
                    ALIASES.get(re.sub(r"[\s_()（）]", "", v.lower())) for v in values
                ]
                if "sku" not in keys or n > 10:
                    continue
                if any(keys.count(k) != 1 for k in HEADERS):
                    raise ValueError(
                        "表头缺失或重复，请参照模板填写规格、MOQ 和美元成本。"
                    )
                columns = {k: keys.index(k) for k in HEADERS}
                continue
            raw = {k: values[i] for k, i in columns.items()}
            if not any(raw.values()):
                continue
            item = dict(
                location=f"{sheet.title} · 第 {n} 行",
                sku=raw["sku"].upper()[:40],
                errors=[],
            )
            rows.append(item)
            missing = [k for k, v in raw.items() if not v]
            if missing:
                item["errors"].append("缺少 " + ", ".join(missing))
            elif not re.fullmatch(SKU, raw["sku"].upper()):
                item["errors"].append("SKU 格式应为字母-数字，如 DEMO-31")
            else:
                try:
                    item.update(product(raw))
                except ValueError as exc:
                    item["errors"].append(str(exc))
        if not rows or len(rows) > 500:
            raise ValueError("请按模板填写 1–500 行商品，表头置于前 10 行。")
        counts = Counter(r["sku"] for r in rows)
        for r in rows:
            if counts[r["sku"]] > 1:
                r["errors"].append("表内重复 SKU")
        return rows
    finally:
        book.close()


def quote_rows(text):
    """Read a labelled offer or a table with a known column order, one supplier per page."""

    def field(pattern):
        matches = re.findall(pattern, text, re.I | re.M)
        return matches[0].strip() if len(matches) == 1 else ""

    supplier = field(
        r"^(?:supplier(?: name)?|vendor|供应商(?:名称)?)\s*[:：][ \t]*([^\n]+)"
    )
    table = re.search(
        r"(?im)^SKU\s+(?:Unit\s+)?Price\s*[\[(]?USD[\])]?\s+MOQ\s+Lead\s+time\s*[\[(]?days[\])]?\s*$",
        text,
    )
    excerpts = []
    if table:
        rows = []
        for line in text[table.end() :].splitlines():
            if not re.match(r"(?i)^[A-Z]+-", line):
                continue
            cols = line.split()
            rows.append(cols if len(cols) == 4 else [cols[0], "", "", ""])
            excerpts.append(f"{supplier}\n{table[0].strip()}\n{line}")
    else:
        rows = [
            [
                field(r"^SKU\s*[:：]\s*([^\s]+)[ \t]*$"),
                field(
                    r"^(?:unit\s+(?:price|cost)|单价)\s*(?:[:：]\s*(?:USD|US\$|美元)|\(USD\)\s*[:：])\s*([0-9.]+)(?:\s*(?:/|per)\s*(?:pcs?|piece|rug|张))?[ \t]*$"
                ),
                field(
                    r"^(?:MOQ|minimum order quantity|最小起订量|起订量)\s*[:：]\s*(\d+)(?:\s*(?:pcs|pieces|rugs|张))?[ \t]*$"
                ),
                field(
                    r"^(?:production lead time|lead time|交期|生产周期)\s*[:：]\s*(\d+)\s*(?:days?|天)[ \t]*$"
                ),
            ]
        ]
    for i, (sku, cost, moq, days) in enumerate(rows or [[""] * 4]):
        errors = []
        row = dict(supplier=supplier[:100], sku=sku.upper()[:40], errors=errors)
        row["excerpt"] = (excerpts[i] if excerpts else text)[:1200]
        if not supplier or len(supplier) > 100:
            errors.append("供应商名称缺失或不唯一")
        if not re.fullmatch(SKU, sku.upper()):
            errors.append("SKU 缺失或格式不符")
        for key, value, check in [
            ("unit_cost", cost, price),
            ("moq", moq, lambda v: integer(v, "MOQ")),
            ("days", days, lambda v: integer(v, "生产天数", 3650)),
        ]:
            try:
                row[key] = check(value)
            except ValueError as exc:
                errors.append(
                    str(exc)
                    if value
                    else "缺少或无法确认 "
                    + {"unit_cost": "单价 (USD/张)", "days": "交期 (天)", "moq": "MOQ"}[
                        key
                    ]
                )
        yield row


def ocr_rows(text, kind, location, low=None):
    location += " · OCR"
    if not text.strip():
        return [dict(location=location, errors=["OCR 未识别到清晰文字"])]
    if len(text) > 12000:
        raise ValueError("OCR 识别结果过长，请拆分。")
    if kind == "offers":
        items = list(quote_rows(text))
    else:
        items = [
            dict(text=text[i : i + 600], errors=[]) for i in range(0, len(text), 600)
        ]
    if len(items) > 150:
        raise ValueError("提取超过 150 条，请拆分。")
    return [
        dict(r, ocr=True, uncertain=low or [], location=location + f" · {i + 1}")
        for i, r in enumerate(items)
    ]


def pdf(blob, kind):
    reader = PdfReader(BytesIO(blob))
    if reader.is_encrypted:
        raise ValueError("暂不读取加密 PDF，请上传未加密文本版。")
    if not 1 <= len(reader.pages) <= 30:
        raise ValueError("PDF 需为 1–30 页。")
    rows = []
    scanned = 0
    for n, page in enumerate(reader.pages, 1):
        location = f"第 {n} 页"
        text = "\n".join(
            line.strip()
            for line in (page.extract_text() or "").splitlines()
            if line.strip()
        )
        if len(text) > 12000:
            raise ValueError(f"{location}文本过长，请拆分。")
        if not text:
            from vision import scan

            scanned += 1
            if scanned > 5:
                raise ValueError("单次最多识别 5 页扫描件，请拆分 PDF。")
            raw, low = scan(blob, n - 1, review=True)
            rows.extend(ocr_rows(raw, kind, location, low))
        elif kind == "offers":
            parsed = list(quote_rows(text))
            if all(row["errors"] for row in parsed) and "sku" in text.lower():
                # Some PDF writers store adjacent table cells on separate lines.
                layout = page.extract_text(
                    extraction_mode="layout", layout_mode_space_vertically=False
                )
                aligned = "\n".join(
                    " ".join(line.split())
                    for line in layout.splitlines()
                    if line.strip()
                )
                if re.search(r"(?im)^SKU (?:Unit )?Price", aligned):
                    parsed = list(quote_rows(aligned))
            for row in parsed:
                rows.append(dict(row, location=location))
        else:
            for i in range(0, len(text), 600):
                rows.append(
                    dict(
                        location=f"{location} · 段 {i // 600 + 1}",
                        text=text[i : i + 600],
                        errors=[],
                    )
                )
        if len(rows) > 150:
            raise ValueError("PDF 提取超过 150 条，请拆分。")
    return rows


def inquiry(body):
    text = body.get("text")
    if not isinstance(text, str) or not 1 <= len(text.strip()) <= 4000:
        raise ValueError("请粘贴 1–4000 字符的询盘正文。")
    email = re.search(r"[\w.+-]+@[\w.-]+\.\w+", text)
    clean = re.sub(r"[\w.+-]+@[\w.-]+\.\w+", " ", text)
    import limits

    restricted = clean if limits.has_limits(clean) else ""
    clean = re.sub(
        r"(?i)\b(?:MOQ|minimum order(?: quantity)?)\s*(?:is|of|:)?\s*\d[\d,]*\s*(?:pcs|units|pieces|rugs)?",
        " ",
        clean,
    )
    fields = parse_rules(clean)
    conditions = terms.constraints(clean)
    if USD_PRICE.search(clean):
        conditions["offer"] = str(parse_price(clean, None))
    # A request for a USD quote alone does not supply a target price.
    question = logistics.capture(
        conditions,
        clean if "offer" in conditions else re.sub(r"(?i)USD|美元|美金", "", clean),
    )
    fields.update(conditions)
    if fields.get("lane"):
        fields["destination"] = logistics.LANES[fields["lane"]]["name"]
    requested = [
        label
        for label, pattern in [
            ("MOQ", r"moq|minimum order|起订"),
            (
                "美元单价" if re.search(r"(?i)\bUSD\b", text) else "单价",
                r"price|quote|quotation|报价|单价",
            ),
            ("交期", r"lead[\s-]?time|delivery|交期|交货"),
        ]
        if re.search(pattern, text, re.I)
    ]
    missing = (
        []
        if fields.get("sku")
        else [
            name
            for k, name in [("color", "颜色"), ("material", "材质"), ("size", "尺寸")]
            if not fields.get(k)
        ]
    )
    if not fields.get("quantity"):
        missing.append("采购数量")
    if question or conditions.get("clarification"):
        missing.append(question or conditions["clarification"])
    return dict(
        fields=fields,
        requested=requested,
        missing=missing,
        email=email[0] if email else "",
        restricted=restricted,
    )
