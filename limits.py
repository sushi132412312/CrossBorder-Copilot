"""Explicit procurement limits, independent of the model and its ranking preference."""

import re
from decimal import Decimal as D
from business import SUPPLIERS

SAME = r"同厂|同一(?:家|个)?(?:供应商|工厂|厂家)|一家工厂统一|same (?:supplier|factory|vendor)|single (?:supplier|factory)"
SEA = r"(?:仅限?|只(?:能|允许|走|用|限|可|接受)?|必须)(?:走|使用|用)?海运|(?:不(?:得|能|要|允许|接受|可|走|用)?|禁止|严禁|拒绝)(?:走|使用|用)?空运|(?:ocean|sea)(?: freight)? only|only (?:by )?(?:sea|ocean)|no air(?: freight)?|do not (?:use|ship by) air"
AIR = r"(?:仅限?|只(?:能|走|允许|接受)?|必须)(?:走|使用|用)?空运|(?:禁止|严禁|不接受|不得|不允许|不要)(?:走|使用|用)?海运|air(?: freight)? only|only (?:by )?air|no (?:sea|ocean)(?: freight)?"
CAP = r"上限|不得高于|不(?:能|得|可)?超(?:过)?|最多|最高|至多|预算|封顶|限价|不能高于|(?:美元|美金|\d)\s*以内|≤|<=|budget|cap\b|maximum|max\b|at most|up to|no more than|must not exceed|not to exceed"
TOTAL = r"整单|总(?:价|额|预算|金额|上限)|订单预算|合计|total|entire order|order budget"
PIN = r"只允许|只接受|仅允许|仅限|只能(?:用|由|选)|只用|必须由|必须使用|指定|only (?:use|from|allow)|must (?:use|source from|buy from)|supplier only"
BAN = r"排除|不接受|禁止使用|禁用|不要用|不得使用|exclude|avoid|do not use"
UNIT = r"每张|单价|per (?:rug|unit|piece)|unit price|each"
FREE = rf"(?:不需要|不必|无需|不用|不要求|可以不|不强制|不一定要|不限制|不需)(?:由|是|在)?(?:{SAME})|(?:no need for (?:the )?|not necessarily (?:the )?)(?:{SAME})|different suppliers allowed"
COUNT = r"(?:(?:最多|至多|不超过|限)\s*(\d+|[一二两三四五六七八])\s*家(?:供应商|工厂|厂家)?|(?:at most|max(?:imum)?|no more than)\s*(\d+)\s*(?:suppliers?|factories|vendors?))"
STRICT = (
    r"(?<!不)(?<!不能)(?<!不得)低于|小于|(?<!no )less than|\bunder\b|\bbelow\b|<(?![=])"
)
CAP += rf"|别(?:再)?超(?:过)?|不能再高|不能更高|不能高过|不得高过|不可高于|别高于|no higher than|not above|cannot exceed|{STRICT}"
BAN += r"|不要(?:由|选|找)?|不选|别选|别用|不能用|不能选|不用|不要选择|except\b|excluding\b"
SEA += r"|空运(?:不接受|不行|不可以|不要|除外)"
PIN += r"|只考虑|仅考虑|只能从|仅从|必须从|只从|只选|必须找|只能找|exclusively from|only consider"
BAN += r"|不允许(?:由|从|使用|选择)?|不得由|不得选择|禁止选择|不得从|不能从|不可用|never use|do not source from"
AIR += r"|海运(?:不接受|不行|不可以|不要|除外)"
NUMBER = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
MONEY = re.compile(
    rf"(?i)(?:USD|US\$|\$)\s*({NUMBER})(?!\d|\.\d|\s*%)|(?<![\d.])({NUMBER})\s*(?:美元|美金|USD\b)"
)


def has_limits(text):
    return bool(
        re.search("|".join((SAME, SEA, AIR, PIN, BAN, COUNT, "除外")), text, re.I)
        or (
            re.search(CAP, text, re.I)
            and re.search(
                r"USD|\$|美元|美金|预算|限价|单价|budget|price|EUR|CNY|€|¥", text, re.I
            )
        )
    )


def canonical(name):
    return re.sub(r"\s+", " ", name.strip()).casefold()


def vendor(value):
    key = canonical(value.strip(" :：\"'“”"))
    for s in SUPPLIERS:
        if key in {
            s["id"].lower(),
            "工厂" + s["id"].lower(),
            "factory " + s["id"].lower(),
        }:
            return canonical(s["name"])
    return key


def extract(text):
    hard = {}

    def set_one(key, value):
        if key in hard and hard[key] != value:
            raise ValueError("同一硬性条件出现多个值，请先消除冲突。")
        hard[key] = value

    for m in re.finditer(COUNT, text, re.I):
        n = m[1] or m[2]
        n = (
            int(n)
            if n.isdigit()
            else "一二三四五六七八".index(n.replace("两", "二")) + 1
        )
        if not 1 <= n <= 8:
            raise ValueError("供应商数量应为 1–8 家。")
        set_one("max_suppliers", n)
    text = re.sub(COUNT, " ", text, flags=re.I)
    if re.search(FREE, text, re.I):
        text = re.sub(FREE, " ", text, flags=re.I)
        if re.search(SAME, text, re.I):
            raise ValueError("请确认是否要求同一家供应商。")
    if re.search(SAME, text, re.I):
        hard["common"] = True
    for regex, mode in [(SEA, "sea"), (AIR, "air")]:
        if re.search(regex, text, re.I):
            set_one("transport", mode)
            text = re.sub(regex, " ", text, flags=re.I)
    text = re.sub(SAME, " ", text, flags=re.I)
    text = re.sub(r"(?:[，,。；;]\s*)?不能再高(?:了)?", "不能再高", text)
    parts = re.split(r"[，；;。\n]|,(?!\d{3}(?!\d))", text)
    cleaned = []
    for part in parts:
        clause = part.strip()
        if re.search(
            r"(?:不低于|不能低于|不得低于|at least|no less than)", clause, re.I
        ) and MONEY.search(clause):
            raise ValueError("请确认最低可接受价格与最高报价的区别。")
        if re.search(
            r"(?:不超过|别超过|上限|低于|不得超过)\s*\d+(?:\.\d+)?\s*(?:元|人民币|欧元)",
            clause,
        ):
            raise ValueError("仅支持美元预算，请核对币种。")
        if re.search(CAP, clause, re.I) and re.search(
            r"USD|\$|美元|美金|预算|限价|单价|每张|总价|总额|budget|price cap|unit price|EUR|CNY|€|¥",
            clause,
            re.I,
        ):
            found = list(MONEY.finditer(clause))
            if len(found) != 1 or re.search(
                r"EUR|CNY|CAD|AUD|RMB|€|¥|平方米|/m2|per sqm|sq\.? ?m|负|[-−]\s*(?:USD|\$|\d+\s*美元)",
                clause,
                re.I,
            ):
                raise ValueError("请单列每张美元上限或订单总预算，金额应为正数。")
            m = found[0]
            amount = D((m[1] or m[2]).replace(",", ""))
            if amount <= 0 or amount > 10**14 or amount.as_tuple().exponent < -2:
                raise ValueError("预算须为正数且最多两位小数。")
            if re.search(TOTAL, clause, re.I) and re.search(UNIT, clause, re.I):
                raise ValueError("请分别列出单价和整单预算。")
            total = re.search(TOTAL, clause, re.I) or (
                re.search(r"预算|budget", clause, re.I)
                and not re.search(UNIT, clause, re.I)
            )
            field = "total_cap" if total else "unit_cap"
            set_one(field, f"{amount:.2f}")
            if re.search(STRICT, clause, re.I):
                hard[field + "_strict"] = True
            clause = clause[: m.start()] + " " + clause[m.end() :]
        clause = re.sub(r"仅用已核实|只用已审核|仅限已核实|只用已核实", "", clause)
        clause = re.sub(r"不要选择", "不要选", clause)
        if clause.endswith("除外"):
            clause = "排除" + clause[:-2]
        # Names must be delimited. An unknown name cannot silently become a wildcard.
        match = re.search(rf"(?i)(?P<ban>{BAN})|(?P<pin>{PIN})", clause)
        if match:
            tail = clause[match.end() :].strip()
            if re.match(
                r"^(?:走|用)?(?:海运|空运|CIF|FOB)|^(?:加量|延期|改量|增加数量|调整数量)",
                tail,
                re.I,
            ):
                cleaned.append(clause)
                continue
            tail = re.sub(
                r"^(?:供应商|厂家|工厂|supplier\b|factory\b|vendor\b)?\s*(?:为|是|[:：])?\s*",
                "",
                tail,
                flags=re.I,
            )
            name = re.split(
                r"供货|生产|提供|采购|报价|发货|的货|[。!！?？]|(?i:\s+(?:for|to supply|to produce|at|with)\s+)",
                tail,
            )[0].strip(" .")
            if not name:
                raise ValueError("请明确指定或排除的供应商名称。")
            if match["ban"]:
                if re.search(r"加量|延期|改量|增加数量|调整数量|再涨价", name):
                    raise ValueError("请单独确认数量、期限和预算。")
                for token in re.split(r"、|\s+and\s+", name, flags=re.I):
                    hard.setdefault("exclude", []).append(vendor(token))
            else:
                set_one("supplier", vendor(name))
        cleaned.append(clause)
    if hard.get("supplier") in hard.get("exclude", []):
        raise ValueError("指定供应商也在排除清单中，请核实。")
    return hard, "，".join(cleaned)


def vendor_error(hard, option):
    key = canonical(option["name"])
    if hard.get("supplier") and key != hard["supplier"]:
        return "非指定供应商"
    if key in hard.get("exclude", []):
        return "已排除"


def check(sheet):
    limits = sheet["conditions"].get("limits", {})
    lines = sheet["lines"]
    if any(vendor_error(limits, l["chosen"]) for l in lines):
        raise ValueError("选中工厂与供应商限制不一致。")
    if (
        limits.get("common")
        and len({canonical(l["chosen"]["name"]) for l in lines}) > 1
    ):
        raise ValueError("必须由同一家工厂供货。")
    if len({canonical(l["chosen"]["name"]) for l in lines}) > limits.get(
        "max_suppliers", 8
    ):
        raise ValueError("超出供应商数量限制。")
    ship = sheet["shipping"]
    if limits.get("transport") and (
        not ship or (ship["mode"] == "AIR") != (limits["transport"] == "air")
    ):
        raise ValueError("运输方式不符合要求。")
    if "unit_cap" in limits and any(
        l["unit_price"] > ceiling(limits, "unit_cap") for l in lines
    ):
        raise ValueError("单价超过硬性上限。")
    if "total_cap" in limits and sheet["total_price"] > ceiling(limits, "total_cap"):
        raise ValueError("报价超过订单总预算。")


def ceiling(hard, key):
    return D(hard[key]) - (D(".01") if hard.get(key + "_strict") else 0)
