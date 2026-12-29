"""Reuse the 120 development prompts, then run an isolated V3.4 extension."""

import argparse
import base64
import json
import tempfile
from contextlib import nullcontext
from datetime import date, timedelta
from math import ceil
from io import BytesIO
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

import documents
import evaluate_v33
import sourcing
import storage
import vision
from copilot import ROOT
from document_readers import ocr_rows
from knowledge import Knowledge
from local_model import local_server


def extension():
    one = "DEMO-01 500 张，20 天内生产，最低成本，"
    cif = one + "CIF Los Angeles，最低毛利率 25%，"
    for cap in (15, 22, 25, 26, 27, 27.19, 27.20, 28, 30, 42):
        yield (
            "单价边界",
            cif + f"最高单价 USD {cap}",
            "clarify" if cap < 27.20 else "CIF",
        )
    for cap in (
        9500,
        11000,
        12400,
        13000,
        13599,
        13599.99,
        13600,
        13600.01,
        13750,
        20000,
    ):
        yield (
            "订单预算",
            cif + f"total budget USD {cap:,}.",
            "clarify" if cap < 13600 else "CIF",
        )
    for name in [
        "Orion",
        "Northwind",
        "Cedar Mill",
        "Oak Mill",
        "Sun Works",
        "Blue",
        "Luma",
        "Valley",
    ]:
        yield "指定工厂", one + "only use " + name, "clarify"
    for qty in (500, 550, 600, 700, 800):
        yield "指定工厂", f"DEMO-01 {qty} 张，指定供应商 Oak Mills", "Oak Mills"
        yield (
            "同厂采购",
            f"DEMO-01 {qty} 张，DEMO-02 150 张，20 天内生产，必须同厂，最低成本",
            "禾川织造",
        )
    for limit in ("只能海运", "禁止空运", "sea only", "no air freight", "必须走海运"):
        for days in (22, 45):
            yield (
                "运输限制",
                one + limit + f"，发往洛杉矶，含运费，{days} 天内到港",
                "clarify" if days == 22 else "CIF",
            )
    for question in [
        "查文档 DEMO-01 Oak Mills 的最低起订量是多少？",
        "查文档 DEMO-01 Oak Mills 的报价是否还在有效期内？",
        "What is the current lead time for DEMO-01 from Oak Mills?",
        "Is the Oak Mills quote for DEMO-01 still valid?",
        "What is the minimum order quantity for DEMO-01 from Oak Mills?",
    ]:
        yield "指定来源检索", question, "Oak Mills"
        yield "指定来源检索", question.replace("Oak Mills", "Northwind"), "unknown"
    for text, expected in json.loads(
        (ROOT / "tests/fixtures/v34_holdout.json").read_text("utf8")
    ):
        yield "手写留出题", text, expected
    for n in range(1, 31):
        yield "缩放图 Recall@5", f"DEMO-{n:02}", f"DEMO-{n:02}"
    yield (
        "扫描页 OCR",
        "supplier-example.pdf · 1",
        ["Oak Mills", "DEMO-01", "17.60", 100, 18],
    )


def evaluate(local):
    report = evaluate_v33.evaluate(local)
    documents.review_offer(
        dict(
            id=1,
            status="approved",
            expiry=(date.today() + timedelta(days=2)).isoformat(),
            note="Synthetic fixture",
        )
    )
    kb = Knowledge(vectors=local, imports=documents.passages)
    for group, text, expected in extension():
        start = perf_counter()
        try:
            if group == "指定来源检索":
                hits = kb.search(text)
                actual = hits[0].get("supplier") if hits else "unknown"
            elif group == "缩放图 Recall@5":
                probe = vision.image(vision.photo(text)).resize((150, 216))
                matches = vision.search(
                    dict(content=base64.b64encode(vision.jpeg(probe)).decode())
                )["matches"]
                actual = [m["sku"] for m in matches]
            elif group == "扫描页 OCR":
                # Page 1 rasterized once at 144 dpi, avoiding host font substitution.
                raster = vision.image((ROOT / "data/supplier-scan.png").read_bytes())
                scanned = BytesIO()
                raster.save(scanned, format="PDF", resolution=144, quality=96)
                raw = vision.scan(scanned.getvalue(), 0)
                row = ocr_rows(raw, "offers", "1")[0]
                actual = [
                    row["supplier"],
                    row["sku"],
                    f"{float(row['unit_cost']):.2f}",
                    row["moq"],
                    row["days"],
                ]
            else:
                result = sourcing.start(dict(message=text, use_model=False))
                actual = result["status"]
                if actual == "ready":
                    sheet = result["sheet"]
                    actual = (sheet["shipping"] or {}).get("mode") or ", ".join(
                        sorted({line["chosen"]["name"] for line in sheet["lines"]})
                    )
            passed = (
                expected in actual if group == "缩放图 Recall@5" else actual == expected
            )
        except Exception as exc:
            actual = f"{type(exc).__name__} {exc}"
            passed = False
        report["cases"].append(
            dict(
                group=group,
                text=text,
                expected=expected,
                actual=actual,
                passed=passed,
                ms=round((perf_counter() - start) * 1000, 2),
                tokens=0,
                fallback=False,
            )
        )
    times = sorted(r["ms"] for r in report["cases"])
    report.update(
        passed=sum(r["passed"] for r in report["cases"]),
        count=len(times),
        mean=round(sum(times) / len(times), 2),
        p95=times[ceil(0.95 * len(times)) - 1],
    )
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--local", action="store_true")
    parser.add_argument("--write", action="store_true")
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
        (ROOT / "data/benchmark34.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf8"
        )
    if report["passed"] != report["count"]:
        raise SystemExit(1)
