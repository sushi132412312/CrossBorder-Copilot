"""Opt-in CRM defaults. Preview never updates the inquiry, customer or sales ledger."""

import json
import re
from decimal import Decimal
from typing import Literal
from pydantic import BaseModel, ConfigDict, ValidationError, Field
import crm
import logistics
import storage
from copilot import positive, parse_rules


class Profile(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    sku: str = Field(default="", max_length=24)
    quantity: str = Field(default="", pattern=r"^(?:[1-9]\d{0,8})?$")
    lane: Literal["", "LAX", "HAM", "TYO"] = ""
    mode: Literal["", "sea", "air"] = ""
    cap: str = Field(default="", pattern=r"^(?:[0-9]{1,9}(?:\.\d{1,2})?)?$")
    verified: bool = False


def preview(profile, text):
    if not isinstance(text, str) or len(text) > 1500:
        raise ValueError("请核对本次需求。")
    skus = re.findall(r"(?i)[a-z]+-\d+", text)
    pieces = []
    skipped = []

    def add(value, conflict, label):
        if conflict:
            skipped.append(label)
        else:
            pieces.append(value)

    fields = parse_rules(text) if len(skus) <= 1 else {}
    spec = bool(set(fields) & {"color", "material", "size"})
    changed = (bool(skus) and skus[0].upper() != profile.get("sku")) or (
        not skus and spec and bool(profile.get("sku"))
    )
    if profile.get("sku"):
        add(profile["sku"], skus or spec, "商品")
    if profile.get("quantity"):
        add(
            profile["quantity"] + " 张",
            changed or len(skus) > 1 or fields.get("quantity"),
            "数量",
        )
    if profile.get("lane"):
        add(
            "发往" + logistics.LANES[profile["lane"]]["label"],
            re.search(
                r"洛杉矶|汉堡|东京|Los Angeles|Hamburg|Tokyo|LAX|HAM|TYO|发往|送至|运至|ship to|目的地|不含运|仅商品|FOB",
                text,
                re.I,
            ),
            "目的地",
        )
    if profile.get("mode"):
        add(
            "只能海运" if profile["mode"] == "sea" else "只能空运",
            re.search(r"海运|空运|FOB|CIF|DDP|air|sea|ocean|仅商品|不含运", text, re.I),
            "运输",
        )
    if profile.get("cap"):
        add(
            "最高单价 USD " + profile["cap"],
            changed
            or len(skus) > 1
            or re.search(
                r"USD|美元|预算|价格|单价|美金|budget|price|[$€¥]", text, re.I
            ),
            "限价",
        )
    if profile.get("verified"):
        add(
            "仅用已核实报价",
            re.search(r"演示|已核实|工厂|verified|catalog", text, re.I),
            "报价来源",
        )
    return dict(clauses=pieces, skipped=skipped)


def handle(body):
    client = positive(body["client"])
    action = body.get("action", "read")
    with storage.connect() as db:
        db.execute("BEGIN IMMEDIATE" if action in ("save", "delete") else "BEGIN")
        crm.find(db, client)
        row = db.execute(
            "SELECT * FROM preferences WHERE client=?", (client,)
        ).fetchone()
        revision = row["revision"] if row else 0
        profile = json.loads(row["data"]) if row else {}
        if action == "read":
            return dict(
                profile=profile,
                revision=revision,
                **preview(profile, body.get("message", "")),
            )
        if (
            action not in ("save", "delete")
            or type(body.get("revision")) is not int
            or body["revision"] != revision
        ):
            raise ValueError("偏好已变化或请求无效，请重新打开。")
        if action == "delete":
            profile = {}
        else:
            try:
                validated = Profile.model_validate(
                    {
                        k: v
                        for k, v in body.items()
                        if k not in {"client", "action", "revision"}
                    }
                )
            except ValidationError as exc:
                raise ValueError("请核对商品、数量、限价和运输偏好。") from exc
            profile = validated.model_dump(exclude_defaults=True)
            if not profile:
                raise ValueError("请选择至少一项偏好，或使用清除按钮。")
            if validated.sku:
                storage.product(db, validated.sku)
            if validated.cap and Decimal(validated.cap) <= 0:
                raise ValueError("单价上限必须为正。")
        db.execute(
            "INSERT OR REPLACE INTO preferences VALUES(?,?,?)",
            (client, storage.encode(profile), revision + 1),
        )
        crm.add_event(db, client, "更新采购偏好" if profile else "清除采购偏好")
        return dict(profile=profile, revision=revision + 1)
