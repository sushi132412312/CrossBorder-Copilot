"""V3.6 synthetic visual robustness and independent routing checks."""

import argparse
import base64
from contextlib import nullcontext
import json
from math import ceil
from pathlib import Path
import tempfile
from time import perf_counter
from unittest.mock import patch

import numpy as np
from PIL import Image
import evaluate_v35
from copilot import ROOT
from local_model import local_server
import storage, sourcing, vision, visual_encoder as ve


def probes():
    for n in range(1, 31):
        sku = f"DEMO-{n:02}"
        im = vision.image(vision.photo(sku))
        for label, pic in [
            (
                "白边",
                Image.fromarray(
                    np.pad(
                        np.asarray(im),
                        ((54, 54), (38, 38), (0, 0)),
                        constant_values=255,
                    )
                ),
            ),
            ("中心裁切", im.crop((50, 72, 250, 360))),
            ("横置", im.transpose(Image.Transpose.ROTATE_90)),
            ("低分辨率", im.resize((75, 108))),
        ]:
            yield label, sku, base64.b64encode(vision.jpeg(pic)).decode()


def visual():
    variants = ["opencv", "clip", "hybrid"] if ve.available() else ["opencv", "hybrid"]
    results = []
    for label, sku, blob in probes():
        for method in variants:
            start = perf_counter()
            response = vision.search(dict(content=blob, method=method))
            ids = [item["sku"] for item in response["matches"]]
            rank = ids.index(sku) + 1 if sku in ids else 0
            results.append(
                dict(
                    method=method,
                    label=label,
                    sku=sku,
                    rank=rank,
                    ids=ids,
                    ms=round((perf_counter() - start) * 1000, 2),
                )
            )
    scores = []
    for method in variants:
        for label in ("白边", "中心裁切", "横置", "低分辨率", "全部"):
            rows = [
                r
                for r in results
                if r["method"] == method and (r["label"] == label or label == "全部")
            ]
            scores.append(
                dict(
                    method=method,
                    label=label,
                    count=len(rows),
                    first=sum(r["rank"] == 1 for r in rows),
                    found=sum(r["rank"] > 0 for r in rows),
                    mrr=round(
                        sum(1 / r["rank"] for r in rows if r["rank"]) / len(rows), 4
                    ),
                    ms=round(sum(r["ms"] for r in rows) / len(rows), 2),
                )
            )
    return scores, results


def evaluate(local):
    report = evaluate_v35.measure(local)
    cases = report["cases"]
    scores, results = visual()
    report["vision"] = scores
    report["clip"] = ve.available()
    for r in results:
        if r["method"] != "hybrid":
            continue
        cases.append(
            dict(
                group="图片 · " + r["label"],
                text=r["sku"],
                expected=r["sku"],
                actual=r["ids"],
                passed=r["rank"] > 0,
                ms=r["ms"],
                tokens=0,
                fallback=False,
            )
        )
    for text, expected in json.loads(
        (ROOT / "tests/fixtures/v36_holdout.json").read_text("utf8")
    ):
        start = perf_counter()
        t = sourcing.start(dict(message=text, source="catalog", use_model=local))
        actual = "clarify"
        if t["status"] == "ready":
            s = t["sheet"]
            ship = s["shipping"] or {}
            actual = [
                s["lines"][0]["chosen"]["id"],
                ship.get("mode"),
                max(l["chosen"]["days"] for l in s["lines"]) + (ship.get("days") or 0),
            ]
        cases.append(
            dict(
                group="独立采购题",
                text=text,
                expected=expected,
                actual=actual,
                passed=actual == expected,
                ms=round((perf_counter() - start) * 1000, 2),
                tokens=t["tokens"],
                fallback=any(step.get("fallback") for step in t["steps"]),
            )
        )
    times = sorted(r["ms"] for r in cases)
    report.update(
        count=len(cases),
        passed=sum(r["passed"] for r in cases),
        tokens=sum(r["tokens"] for r in cases),
        fallbacks=sum(r["fallback"] for r in cases),
        mean=round(sum(times) / len(times), 2),
        p95=times[ceil(len(times) * 0.95) - 1],
    )
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--local", action="store_true")
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--no-clip", action="store_true")
    args = parser.parse_args()
    with (
        tempfile.TemporaryDirectory() as tmp,
        patch.object(storage, "DB", Path(tmp) / "bench.db"),
        patch.object(ve, "available", return_value=False)
        if args.no_clip
        else nullcontext(),
        local_server() if args.local else nullcontext(),
    ):
        report = evaluate(args.local)
    print(
        {k: v for k, v in report.items() if k not in ("cases", "vision")},
        "model usage",
        sum(bool(r["tokens"]) for r in report["cases"]),
    )
    for row in report["vision"]:
        if row["label"] in ("全部", "白边"):
            print(row)
    failed = [
        r
        for r in report["cases"]
        if not r["passed"] and not r["group"].startswith("图片 ·")
    ]
    for case in failed:
        print(case)
    if args.local and not report["tokens"]:
        raise SystemExit("No model usage")
    hits = {r["label"]: r["found"] for r in report["vision"] if r["method"] == "hybrid"}
    if failed or hits["白边"] < 27 or hits["全部"] < 117:
        raise SystemExit(1)
    if args.write:
        (ROOT / "data/benchmark36.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf8"
        )
