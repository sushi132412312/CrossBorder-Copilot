"""Parse supported commercial constraints before allowing a model to rank options."""

import re
from decimal import Decimal

from copilot import margin_rate, positive

FASTEST = r"最快|最短|fastest|shortest (?:production|lead) time"
CHEAPEST = r"最便宜|最低成本|成本最低|价格最低|cheapest|lowest (?:cost|price)"
FREIGHT = r"到港|抵港|到货|送达|签收|交货|交付|运输|海运|空运|运费|物流|含运|发往|CIF|FOB|DDP|DAP|FCA|CIP|EXW|freight|shipping|ship to|transit|deliver(?:ed|y)?|arrival|arrive"
LOCK_QTY = r"数量(?:固定|不变|不改|锁定)|(?:不能|不可|不许|不接受|不再|无法|不要)(?:增加|调整|更改|改变|加量|改量|变更数量)|只(?:要|能买|能订)\s*\d+\s*张|fixed quantity|quantity (?:is )?(?:fixed|firm|cannot change)|no (?:quantity changes?|increase|extra units)|(?:cannot|can't|do not) (?:increase|change the quantity)|exactly \d+ (?:units|rugs)"
LOCK_DAYS = r"不能延期|不得延|不可延|不接受延|无法延|不能延|不能推迟|(?:交期|期限|时间)(?:固定|不变|不可变)|必须.{0,8}天|最迟|hard deadline|no (?:delays?|extensions?)|(?:cannot|can't|do not) (?:delay|extend)|deadline is (?:fixed|firm)|must (?:finish|complete|produce)"
MATERIAL = r"涤纶|羊毛|棉|polyester|wool|cotton"
DEPOSIT = r"定金|订金|预付(?:款)?|首付|deposit|down payment|advance payment"
MARGIN = r"目标毛利率?|毛利率?|(?:gross )?margin"
DISCOUNT = r"加价率?|折扣|打折|markup|discount|off\b"
TAGS = {
    "material_pct": MATERIAL,
    "deposit_pct": DEPOSIT,
    "margin_pct": MARGIN,
    "discount": DISCOUNT,
}
DAY_TYPES = {
    "arrival_days": r"到港|抵港|到货|送达|签收|交付|交货|到达|arriv\w*|deliver\w*",
    "transit_days": r"运输|航程|在途|海运|空运|transit|shipping",
    "deadline": r"生产|完工|出厂|交期|production|produc\w*|manufactur\w*|finish\w*",
}


def matches(pattern, text):
    return bool(re.search(pattern, text, re.I))


def locks(text):
    return {
        "fixed_qty": matches(LOCK_QTY, text),
        "fixed_days": matches(LOCK_DAYS, text),
    }


def classify(m, labels, after, before):
    left, right = m.string[: m.start()], m.string[m.end() :]
    for key, pat in labels.items():
        if re.match(after + "(?:" + pat + ")", right, re.I):
            return key
    for key, pat in labels.items():
        if re.search("(?:" + pat + ")" + before + "$", left, re.I):
            return key
    return None


def constraints(text):
    values = {}

    def add(k, v):
        if k in values and values[k] != v:
            raise ValueError("同一条件出现多个值，请分别确认后再报价。")
        values[k] = v

    for m in re.finditer(r"(-?\d+(?:\.\d+)?)\s*[%％]", text):
        key = classify(
            m,
            TAGS,
            r"\s*(?:(?:的|是|为|指的是|is)\s*)?",
            r"\s*(?:为|是|按|[:：]|of|at)?\s*",
        )
        v = m[1]
        if (
            not key
            and re.search(r"按\s*$", text[: m.start()])
            and re.match(r"\s*报价", text[m.end() :])
        ):
            key = "margin_pct"
        if key == "discount":
            raise ValueError("请将加价率或折扣换算为目标毛利率后再报价。")
        if not key:
            add("pending_pct", v)
            add(
                "clarification",
                "这个百分比指毛利率、定金、材质含量还是折扣？请标明用途。",
            )
        elif key == "margin_pct":
            margin_rate(v)
            add(key, v)
        elif not 0 <= Decimal(v) <= 100:
            raise ValueError("材质含量或定金比例须在 0% 至 100% 之间。")
        elif key == "material_pct" and Decimal(v) != 100:
            add("clarification", "目录没有可核验的混纺比例，请先确认材质要求。")
        else:
            add(key, v)
    for m in re.finditer(r"(-?\d+(?:[.,]\d+)?)\s*(?:天|days?)", text, re.I):
        if not re.fullmatch(r"[1-9]\d{0,8}", m[1]):
            raise ValueError("天数必须是正整数。")
        key = classify(
            m,
            DAY_TYPES,
            r"\s*(?:之?内|后|必须|内必须|内完成|完成|内需要)?\s*",
            r"\s*(?:时间|期限|期|上限|为|需|[:：]|within|in|of|by)?\s*",
        )
        add(key or "deadline", positive(m[1]))
        if key == "arrival_days":
            add(
                "arrival_scope",
                "port" if matches(r"到港|抵港|at (?:the )?port", text) else "door",
            )
    return values


def apply_terms(state, text, body):
    pending = state.pop("pending_pct", None)
    if (
        pending
        and not matches("[%％]", text)
        and any(matches(p, text) for p in TAGS.values())
    ):
        text = re.sub(r"^(?:是|指的是|指|it is|it's)\s*", "", text, flags=re.I)
        text = pending + "% " + text
    fields = constraints(text)
    question = fields.pop("clarification", None)
    if pending and not matches("[%％]", text):
        fields["pending_pct"] = pending
        question = "请先确认上一个百分比的用途，例如「是定金」或「是毛利率」。"
    for k in ("margin_pct", "deadline"):
        if body.get(k) not in ("", None):
            if k in fields and str(body[k]) != str(fields[k]):
                raise ValueError("表单与留言中的报价条件不一致。")
            if k == "margin_pct":
                margin_rate(body[k])
                fields[k] = str(body[k])
            else:
                fields[k] = positive(body[k])
    if matches("生产不限|取消期限|不限期|no deadline|^不限$", text):
        state.pop("deadline", None)
        state.pop("fixed_days", None)
    if matches("允许延期|可放宽生产|可以延期", text):
        state.pop("fixed_days", None)
    if matches("允许加量|可以增加数量|允许改量", text):
        state.pop("fixed_qty", None)
    state.update({k: v for k, v in locks(text).items() if v})
    state.update(fields)
    state.setdefault("margin_pct", "25")
    if matches(FASTEST, text):
        state["priority"] = "fastest"
    elif matches(CHEAPEST, text):
        state["priority"] = "cost"
    return question
