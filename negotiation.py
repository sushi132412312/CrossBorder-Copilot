"""Checked follow-ups and evidence for procurement tasks. No writes on simulation."""

import re
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, ValidationError
import limits, terms


class TaskInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    message: str = Field(min_length=1, max_length=1500)
    source: Literal["catalog", "all", "verified"] = "all"
    use_model: bool = False
    parent: int | None = Field(default=None, gt=0)
    amend: bool = False
    restore: int | None = Field(default=None, gt=0)
    acknowledge: bool = False


class Reading(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    choice: Literal["cost", "fastest", "balanced"]
    sku: str
    quantity: str
    unit_cap: str
    total_cap: str
    supplier: str
    excluded: str
    mode: Literal["sea", "air", "unknown"]


def parse(body):
    try:
        return TaskInput.model_validate(body).model_dump()
    except ValidationError as exc:
        raise ValueError("请核对采购内容（1–1500 字）、版本编号和比价范围。") from exc


def schema(text):
    """Constrain decoding to spans from this message, including an abstention."""

    def choice(values):
        return dict(type="string", enum=list(dict.fromkeys(["", *values])))

    amounts = [m[1] or m[2] for m in limits.MONEY.finditer(text)]
    vendors = [s["name"] for s in limits.SUPPLIERS if s["name"] in text]
    vendors += re.findall(
        r"\b[A-Z][a-z]+ (?:Mills|Textiles|Loom|Weaving|Factory)\b", text
    )
    attrs = {
        "choice": dict(type="string", enum=["cost", "fastest", "balanced"]),
        "sku": choice(re.findall(r"[a-z]+-\d+", text, re.I)),
        "quantity": choice(
            re.findall(r"(?<![\d.])\d+(?=\s*(?:张|件|pcs|units?|rugs?))", text, re.I)
        ),
        "unit_cap": choice(amounts),
        "total_cap": choice(amounts),
        "supplier": choice(vendors),
        "excluded": choice(vendors),
        "mode": dict(
            type="string",
            enum=["unknown"]
            + (
                ["sea", "air"]
                if re.search(
                    terms.FREIGHT + "|" + limits.SEA + "|" + limits.AIR, text, re.I
                )
                else []
            ),
        ),
    }
    return dict(
        type="object",
        properties=attrs,
        required=list(attrs),
        additionalProperties=False,
    )


def audit(reading, req, text):
    r = Reading.model_validate(reading)
    h = req["conditions"]["limits"]
    fields = r.model_dump(exclude={"choice"})
    names = {limits.canonical(x) for x in h.get("exclude", [])}
    accepted = {}
    rejected = []
    for key, value in fields.items():
        v = value.strip().lower()
        if v in {"", "null", "none", "unknown", "n/a"}:
            continue
        if key == "mode":
            mode = h.get("transport") or {"CIF": "sea", "FOB": "sea", "AIR": "air"}.get(
                req["conditions"].get("required_mode")
            )
            ok = mode == v
        else:
            ok = v in text.lower()
            if key in {"unit_cap", "total_cap"}:
                ok = (
                    ok
                    and key in h
                    and bool(re.fullmatch(limits.NUMBER, v))
                    and limits.D(v.replace(",", "")) == limits.D(h[key])
                )
            elif key in {"sku", "quantity"}:
                ok = ok and any(
                    str(item.get(key, "")).lower() == v for item in req["items"]
                )
            elif key == "supplier":
                ok = ok and limits.vendor(v) == h.get("supplier")
            elif key == "excluded":
                ok = ok and limits.vendor(v) in names
        if ok:
            accepted[key] = value
        else:
            rejected.append(key)
    return r.choice, accepted, rejected


def evidence(text):
    result = []
    for clause in re.split(r"[，；;。\n]|,(?!\d{3}(?!\d))", text):
        clause = clause.strip()
        if not clause:
            continue
        tags = []
        for pattern, tag in [
            (
                r"[a-z]+-\d+|\d+\s*(?:张|units?|rugs?|件)|涤纶|米色|polyester|cotton|wool",
                "商品",
            ),
            (r"USD|美元|美金|\$|预算|budget", "价格"),
            (terms.MARGIN, "毛利"),
            (
                terms.FREIGHT
                + r"|洛杉矶|汉堡|东京|Los Angeles|Tokyo|Hamburg|"
                + limits.SEA
                + "|"
                + limits.AIR,
                "运输",
            ),
            (r"\d+\s*(?:天|days?)", "期限"),
            (
                "|".join([limits.SAME, limits.BAN, limits.PIN, limits.COUNT, "除外"]),
                "供货",
            ),
            (terms.FASTEST + "|" + terms.CHEAPEST + "|均衡|优先|balanced", "偏好"),
        ]:
            if re.search(pattern, clause, re.I):
                tags.append(tag)
        result.append(dict(source=clause, fields=tags))
    return result


# A delta can replace only an explicitly named slot. Original clauses remain the audit trail.
def amend(old, delta):
    text = old.strip().rstrip("。")
    delta = re.sub(
        r"(?<![\d.,])\d{1,3}(?:,\d{3})+(?![\d,])",
        lambda m: m[0].replace(",", ""),
        delta,
    )
    text = re.sub(
        r"(?i)\b(\d+)\s+(?:units?|pieces?|rugs?|pcs)\s+of\s+([a-z]+-\d+)\b",
        r"\2 \1 units",
        text,
    )
    delta = re.sub(
        r"(?:其他|其它|其余)(?:条件|要求)?不变|everything else unchanged",
        "",
        delta,
        flags=re.I,
    )
    for part in re.split(r"[，；;。\n]|,(?!\d{3}(?!\d))", delta):
        part = part.strip()
        if not part:
            continue
        relative = re.fullmatch(
            r"(?i)(?:([a-z]+-\d+)\s*)?(?:数量)?\s*(再加|追加|增加|减少|减去|减掉|再减|add|increase by|reduce by)\s*(\d+)\s*(张|件|units?|%|％)?",
            part,
        )
        if relative:
            from sourcing import requirements
            from decimal import Decimal

            rows = requirements(dict(message=text))["items"]
            sku, verb, amount, unit = relative.groups()
            rows = [r for r in rows if not sku or r.get("sku") == sku.upper()]
            if len(rows) != 1:
                raise ValueError("请指定要增减数量的 SKU。")
            qty = rows[0]["quantity"]
            change = (
                Decimal(amount) * qty / 100 if unit in ("%", "％") else Decimal(amount)
            )
            target = qty + (
                -change
                if verb.lower() in ("减少", "减去", "减掉", "再减", "reduce by")
                else change
            )
            if not 1 <= target < 10**9 or target != int(target) or not change:
                raise ValueError("调整后数量需为正整数，请指定具体张数。")
            part = (sku or "") + " 改为 " + str(int(target)) + " 张"
            part = part.strip()
        if re.fullmatch(r"(?:运输(?:方式)?)?(?:改为|改成|换成)(?:海运|空运)", part):
            text = re.sub(
                limits.SEA + "|" + limits.AIR + r"|空运|海运|air freight|by air",
                "",
                text,
                flags=re.I,
            )
            text += "，只能" + part[-2:]
            continue
        removal = re.fullmatch(
            r"(?:取消|删除|解除)(单价上限|最高单价|总预算|预算限制|预算上限|预算)", part
        )
        replacement = re.fullmatch(
            r"(?:单价上限|最高单价|每张上限|总预算|整单预算|预算)(?:改到|改为|改成|调整为|设为|为|:|：)?\s*(每张)?\s*(?:USD|\$)?\s*(\d+(?:\.\d+)?)\s*(?:美元|美金)?",
            part,
            re.I,
        )
        if removal or replacement:
            fields_to_change = [
                "unit_cap" if ("单价" in part or "每张" in part) else "total_cap"
            ]
            if removal and removal[1] in ("预算", "预算限制", "预算上限"):
                fields_to_change = ["unit_cap", "total_cap"]
            kept = []
            removed = False
            for clause in re.split(r"[，；;。\n]|,(?!\d{3}(?!\d))", text):
                if not limits.MONEY.search(clause) or not set(
                    limits.extract(clause)[0]
                ).intersection(fields_to_change):
                    kept.append(clause)
                    continue
                if set(evidence(clause)[0]["fields"]) - {"价格"} or re.search(
                    r"[a-z]+-\d+|\d+\s*张|%|洛杉矶|Los Angeles", clause, re.I
                ):
                    raise ValueError("价格和其他条件写在同一句，请分开填写后调整。")
                removed = True
            if removal and not removed:
                raise ValueError("未找到对应预算，请核对原始需求。")
            if replacement:
                kept.append(
                    (
                        "最高单价 USD "
                        if fields_to_change[0] == "unit_cap"
                        else "总预算 USD "
                    )
                    + replacement[2]
                )
            text = "，".join(kept)
            continue
        update = re.fullmatch(
            r"(?i)(?:把\s*)?(?:([a-z]+-\d+)\s*(?:的)?)?(?:数量|quantity|qty)?\s*(?:调整为|改成|改到|改为|变更为|增加到|换成|change to|to|:|：)?\s*([1-9]\d{0,8})\s*(?:张|件|units?|rugs?|pcs)?",
            part,
        )
        if update:
            sku, qty = update.groups()
            skus = list(re.finditer(r"[a-z]+-\d+", text, re.I))
            if (len(skus) > 1 and not sku) or (
                sku and sku.upper() not in {m[0].upper() for m in skus}
            ):
                raise ValueError(
                    "请标明现有 SKU 和对应数量，例如 DEMO-01 改为 800 张。"
                )
            index = next(
                (i for i, m in enumerate(skus) if sku and m[0].lower() == sku.lower()),
                0,
            )
            start = skus[index].end() if len(skus) > 1 else 0
            end = skus[index + 1].start() if index + 1 < len(skus) else len(text)
            segment = text[start:end]
            pattern = r"(?i)(?<![\d.,$])(?:\d{1,3}(?:,\d{3})+|\d+)(?=\s*(?:张|件|units?\b|pcs\b|(?:[a-z]+\s+){0,4}rugs?\b))"
            if len(re.findall(pattern, segment)) > 1:
                raise ValueError("多处数量，请直接编辑完整需求。")
            value, n = re.subn(pattern, qty, segment, count=1)
            if not n:
                if len(skus) > 1:
                    raise ValueError("请直接补充对应商品数量。")
                value += "，" + qty + " 张"
            text = text[:start] + value + text[end:]
            continue
        fields = [
            (
                r"(?:目标)?毛利率",
                r"(?:(?:目标|最低)?毛利率?\s*\d+(?:\.\d+)?\s*%|\d+(?:\.\d+)?\s*%\s*(?:毛利率?|margin))",
                r"(\d+(?:\.\d+)?)\s*%",
                r"毛利率 \1%",
            ),
            (
                r"生产(?:期限|交期|时间)?|交期",
                r"(?:生产(?:期限|交期)?\s*\d+\s*天(?:内)?|\d+\s*天(?:内)?\s*生产)",
                r"([1-9]\d*)\s*天",
                r"\1 天内生产",
            ),
            (
                r"最高单价|单价上限|每张上限",
                r"(?:最高单价|单价上限|每张上限|每张别超过|每张最多)\s*(?:USD|\$)?\s*\d+(?:\.\d+)?\s*(?:美元|美金)?",
                r"(?:USD|\$)?\s*(\d+(?:\.\d+)?)\s*(?:美元|美金)?",
                r"最高单价 USD \1",
            ),
            (
                r"总预算|整单预算",
                r"(?:总预算|整单预算)\s*(?:USD|\$)?\s*[\d,]+(?:\.\d+)?\s*(?:美元|美金)?",
                r"(?:USD|\$)?\s*(\d+(?:\.\d+)?)\s*(?:美元|美金)?",
                r"总预算 USD \1",
            ),
        ]
        for label, pattern, value, template in fields:
            m = re.fullmatch(
                rf"(?:{label})\s*(?:调整为|改为|改到|改成|设为|为|:|：)?\s*{value}",
                part,
                re.I,
            )
            if not m:
                continue
            change = m.expand(template)
            text, n = re.subn(pattern, change, text, flags=re.I)
            if not n:
                text += "，" + change
            break
        else:
            if re.fullmatch(r"成本优先|交期优先|生产最快|均衡优先|最低成本", part):
                text = re.sub(
                    r"成本优先|交期优先|生产最快|均衡优先|最低成本|最快生产", "", text
                )
            elif not any(d["fields"] for d in evidence(part)) or re.search(
                r"取消|撤销|改为|改成|不再|instead|remove", part, re.I
            ):
                raise ValueError("这次修改含义不明确，请直接编辑完整需求后另存版本。")
            text += "，" + part
    text = re.sub(r"[，,]\s*[，,]+", "，", text).strip(" ,，")
    if text == old.strip().rstrip("。"):
        raise ValueError("未识别到修改，请写明需要变更的条件。")
    if len(text) > 1500:
        raise ValueError("合并后超过 1500 字，请精简需求。")
    return text
