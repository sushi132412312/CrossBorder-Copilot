"""Deterministic development scenarios on a disposable workspace. No network model required."""

import argparse
import base64
import json
import tempfile
from contextlib import nullcontext
from decimal import Decimal
from math import ceil
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

import documents
import sourcing
import storage
from copilot import ROOT
from document_readers import inquiry
from knowledge import Knowledge
from local_model import local_server


# Expected answers are authored independently of application tools and model output.
def cases():
    for n in [120, 275, 500, 1010, 2000]:
        for loc, port, price in [
            ("CIF Hamburg", "HAM", "USD 22 per rug"),
            ("CIF Tokyo", "TYO", "$22 each"),
            ("CIF Los Angeles", "LAX", "USD 22.00"),
            ("FOB Shanghai, ship to Tokyo", "TYO", "22 USD"),
        ]:
            yield (
                "询盘字段",
                f"Quote {n} grey wool rugs 160 x 230 cm, {loc}. Target {price}, production within 17 days.",
                [n, port, "22.00", 17, loc[:3]],
            )
    for i in range(1, 21):
        sku = f"DEMO-{i:02}"
        yield "目录匹配", f"查询商品 {sku}", sku
    for term, key in [
        ("羊毛和涤纶区别", "M01"),
        ("色卡", "M02"),
        ("试单", "P01"),
        ("交期", "P02"),
        ("报价有效期", "P03"),
        ("阶梯折扣", "P04"),
        ("破损", "P05"),
        ("FOB", "P06"),
        ("swatch", "M02"),
        ("volume discount", "P04"),
        ("refund", "P05"),
        ("CIF", "P06"),
        ("毛利率", "P04"),
        ("试单起订量", "P01"),
    ]:
        yield "检索 Recall@3", "查资料 " + term, key
    for name in ["Oak Mills", "Lake Textiles", "Cedar Loom"]:
        for field in ["交期", "报价"]:
            yield "检索 Recall@3", f"查文档 DEMO-01 {name} 的{field}", name
    for name in [
        "Northwind",
        "ZZZZZ",
        "Oak Mill",
        "Cedar Mill",
        "Lake Fabrics",
        "Orion",
        "Elm Textiles",
        "Meadow",
        "Sun Works",
        "Nova",
    ]:
        for field in ["报价", "交期"]:
            yield "无依据拒答", f"查文档 DEMO-01 {name} 的{field}", "unknown"
    for n in [500, 550, 600, 750, 900]:
        for margin, unit in [(20, "21.50"), (25, "22.94")]:
            yield (
                "任务报价",
                f"DEMO-01 {n} 张，20 天生产，毛利率 {margin}%，最低成本",
                str(Decimal(unit) * n),
            )
        yield (
            "任务报价",
            f"DEMO-01 {n} 张，DEMO-02 300 张，20 天生产，毛利率 25%，最低成本",
            str(Decimal("22.94") * n + Decimal("35.28") * 300),
        )
        yield "条件拦截", f"DEMO-01 {n} 张，5 天生产", "clarify"
    for n in [100, 200, 300, 400, 500]:
        yield "策略选择", f"DEMO-01 {n} 张，优先最快生产", "E"
        yield "策略选择", f"DEMO-01 {n} 张，生产最快，5 天内到港，CIF Tokyo", "clarify"
    for text, expected in [
        (
            "采购 500 张米色涤纶地毯，160×230cm，20 天内生产完成，发往洛杉矶，目标毛利率 25%，最低成本",
            "13600.00",
        ),
        (
            "Please quote 500 beige polyester rugs 160x230 cm, CIF Los Angeles. Production within 20 days. Our target is USD 25 per rug. Lowest cost.",
            "13600.00",
        ),
        (
            "DEMO-01 500 张，DEMO-02 300 张，CIF Los Angeles，20 天内生产，毛利率25%，最低成本",
            "25345.00",
        ),
        ("DEMO-01 500 张，20 天内生产，仅用已核实的 PDF 报价", "clarify"),
        ("DEMO-01 500 张，发往洛杉矶，含运费，22 天内到港，最低成本", "18070.00"),
        ("DEMO-01 500 张，CIF Los Angeles，22 天内到港", "clarify"),
        ("DEMO-01 80 张，DEMO-02 500 张，合并报价", "clarify"),
        ("Please quote DEMO-02 500 units and DEMO-09, same shipment.", "clarify"),
        ("DEMO-01 500 张，含税送到东京", "clarify"),
        ("DEMO-01 500 张，20 天生产，最低成本，客户目标价 USD 30 per rug", "15000.00"),
    ]:
        yield "组合任务", text, expected


def evaluate(local):
    storage.init()
    kb = Knowledge(vectors=local, imports=documents.passages)
    body = dict(
        kind="offers",
        name="demo.pdf",
        content=base64.b64encode(
            (ROOT / "data/supplier-example.pdf").read_bytes()
        ).decode(),
    )
    documents.commit(
        dict(body, expected=documents.preview(body)["expected"], selected="0,1,2")
    )
    results = []
    for group, text, expected in cases():
        start = perf_counter()
        tokens = 0
        fallback = False
        try:
            if group == "询盘字段":
                f = inquiry(dict(text=text))["fields"]
                actual = [
                    f.get(k)
                    for k in ("quantity", "lane", "offer", "deadline", "required_mode")
                ]
            elif group == "目录匹配":
                actual = (
                    storage.chat(dict(message=text), kb).get("product", {}).get("sku")
                )
            elif group == "检索 Recall@3":
                actual = [d.get("supplier") or d["id"] for d in kb.search(text)]
            elif group == "无依据拒答":
                actual = storage.chat(dict(message=text), kb)["status"]
            else:
                r = sourcing.start(dict(message=text, use_model=local))
                tokens = r["tokens"]
                fallback = any(s.get("fallback") for s in r["steps"])
                actual = r["status"]
                if actual == "ready":
                    sheet = r["sheet"]
                    actual = (
                        str(sheet["total_price"])
                        if group in ("任务报价", "组合任务")
                        else sheet["lines"][0]["chosen"]["id"]
                    )
            passed = (
                expected in actual if group == "检索 Recall@3" else expected == actual
            )
        except Exception as exc:
            actual = type(exc).__name__ + " " + str(exc)
            passed = False
        results.append(
            dict(
                group=group,
                text=text,
                expected=expected,
                actual=actual,
                passed=passed,
                ms=round((perf_counter() - start) * 1000, 2),
                tokens=tokens,
                fallback=fallback,
            )
        )
    times = sorted(r["ms"] for r in results)
    return dict(
        mode="Qwen + MiniLM" if local else "Rules",
        passed=sum(r["passed"] for r in results),
        count=len(results),
        mean=round(sum(times) / len(times), 2),
        p95=times[ceil(0.95 * len(times)) - 1],
        tokens=sum(r["tokens"] for r in results),
        fallbacks=sum(r["fallback"] for r in results),
        cases=results,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--local", action="store_true")
    parser.add_argument(
        "--write",
        action="store_true",
        help="Replace the bundled benchmark with these measurements.",
    )
    args = parser.parse_args()
    with (
        tempfile.TemporaryDirectory() as tmp,
        patch.object(storage, "DB", Path(tmp) / "bench.db"),
        local_server() if args.local else nullcontext(),
    ):
        report = evaluate(args.local)
    print({k: v for k, v in report.items() if k != "cases"})
    for result in report["cases"]:
        if not result["passed"]:
            print(result)
    if args.local and not report["tokens"]:
        raise SystemExit("No model usage")
    if args.write:
        (ROOT / "data/benchmark.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf8"
        )
    if report["passed"] != report["count"]:
        raise SystemExit(1)
