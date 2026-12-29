"""Release checks on a disposable workspace, including constraint and ranking diagnostics."""

import argparse
import json
import tempfile
from collections import Counter
from contextlib import nullcontext
from math import ceil
from pathlib import Path
from time import perf_counter
from unittest.mock import patch
from decimal import Decimal as D

import evaluate_v34
import sourcing
import storage
from copilot import ROOT
from local_model import local_server


def additions():
    for phrase in (
        "每张别超过{}美元",
        "每张别超 USD {}",
        "单价低于{}美元",
        "keep each rug under ${}",
    ):
        for n in range(17, 27):
            yield (
                "预算拦截",
                "DEMO-01 500 张，CIF Los Angeles，20 天内生产，毛利率25%，"
                + phrase.format(n),
                "clarify",
            )
    for phrase in ("不要松原地毯", "别选松原地毯", "松原地毯除外", "不选松原地毯"):
        for qty in (500, 525, 550, 575, 600):
            yield "排除供应商", f"DEMO-01 {qty} 张，20 天生产，成本最低，" + phrase, "A"
    for text, expected in [
        ("不用同厂", "C+A"),
        ("无需同一家工厂", "C+A"),
        ("最多1家供应商", "A"),
        ("最多2家供应商", "C+A"),
        ("不需要同厂", "C+A"),
    ]:
        for n in (500, 600):
            yield (
                "供应商数量",
                f"DEMO-01 {n} 张，DEMO-02 150 张，20 天内生产，最低成本，" + text,
                expected,
            )
    for n in (500, 550, 600, 625):
        for limit, expected in [
            ("22.94", "C"),
            ("23.51", "C"),
            ("23.52", "A"),
            ("24.90", "A"),
            ("25.27", "E"),
        ]:
            yield (
                "预算内最快",
                f"DEMO-01 {n} 张，20 天内生产，毛利率25%，生产最快，最高单价 USD {limit}",
                expected,
            )
    for text, expected in json.loads(
        (ROOT / "tests/fixtures/v35_holdout.json").read_text("utf8")
    ):
        yield "独立改写题", text, expected


def decision(task):
    if task["status"] != "ready":
        return task["status"]
    return "+".join(
        dict.fromkeys(line["chosen"]["id"] for line in task["sheet"]["lines"])
    )


def measure(local):
    report = evaluate_v34.evaluate(local)
    results = report["cases"]
    base = len(results)
    for group, text, expected in additions():
        start = perf_counter()
        # Only use catalog sources to keep the independent ground truth fixed.
        task = sourcing.start(
            dict(
                message=text,
                source="catalog",
                use_model=local and group == "独立改写题",
            )
        )
        actual = decision(task)
        results.append(
            dict(
                group=group,
                text=text,
                expected=expected,
                actual=actual,
                passed=actual == expected,
                ms=round((perf_counter() - start) * 1000, 2),
                tokens=task["tokens"],
                fallback=any(s.get("fallback") for s in task["steps"]),
            )
        )
    elapsed = sorted(r["ms"] for r in results)
    extra = results[base:]
    blocks = [r for r in extra if r["expected"] == "clarify"]
    opt = [r for r in extra if r["group"] == "预算内最快"]
    # Ablation on the same fixed case: the previous two proposals were E and C.
    pair = ["E" if D(r["text"].split()[-1]) >= D("25.27") else "C" for r in opt]
    checks = Counter()
    for n in (500, 550, 600, 625):
        for phrase, key in [
            ("每张别超25美元", "unit_cap"),
            ("不要松原地毯", "exclude"),
            ("只能海运，发往洛杉矶", "transport"),
            ("最多1家供应商", "max_suppliers"),
        ]:
            req = sourcing.requirements(dict(message=f"DEMO-01 {n} 张，" + phrase))
            checks["missing"] += key not in req["conditions"]["limits"]
            checks["checked"] += 1
    metrics = dict(
        blocked=sum(r["passed"] for r in blocks),
        required=len(blocks),
        best=sum(r["passed"] for r in opt),
        ranked=len(opt),
        pair=sum(v == r["expected"] for v, r in zip(pair, opt)),
        **checks,
    )
    report.update(
        metrics=metrics,
        count=len(results),
        passed=sum(r["passed"] for r in results),
        mean=round(sum(elapsed) / len(results), 2),
        p95=elapsed[ceil(len(elapsed) * 0.95) - 1],
        tokens=sum(r["tokens"] for r in results),
        fallbacks=sum(r["fallback"] for r in results),
    )
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--local", action="store_true")
    parser.add_argument("--write", action="store_true")
    opt = parser.parse_args()
    with (
        tempfile.TemporaryDirectory() as tmp,
        patch.object(storage, "DB", Path(tmp) / "eval.sqlite3"),
        local_server() if opt.local else nullcontext(),
    ):
        report = measure(opt.local)
    print(
        {k: v for k, v in report.items() if k != "cases"},
        "model calls with usage",
        sum(bool(r["tokens"]) for r in report["cases"]),
    )
    for r in report["cases"]:
        if not r["passed"]:
            print(r)
    if (
        report["count"] != report["passed"]
        or report["metrics"]["missing"]
        or (opt.local and not report["tokens"])
    ):
        raise SystemExit(1)
    if opt.write:
        (ROOT / "data/benchmark35.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf8"
        )
