"""Fixed V3.1 acceptance cases, using an isolated sales ledger and optional local Qwen."""

import argparse
import tempfile
from contextlib import nullcontext
from pathlib import Path

import insights
import selling
import storage
from knowledge import Knowledge
from local_model import local_server


def evaluate(model):
    kb = Knowledge()
    passed = []

    def check(name, result, ok):
        steps = result.get("trace", [])
        tokens = (
            sum(t.get("tokens") or 0 for t in steps) if steps else result.get("tokens")
        )
        success = bool(
            ok
            and (
                not model
                or (tokens and not any(t["tool"] == "rules_fallback" for t in steps))
            )
        )
        print(name, "PASS" if success else "MISS", tokens or 0, "tokens", flush=True)
        passed.append(success)

    def chat(text, t=None):
        return storage.chat(dict(message=text, thread=t, use_model=model), kb)

    r = chat("DEMO-01，500张，100%涤纶，20天内生产，报价")
    check(
        "Composition", r, r["status"] == "quoted" and r["state"]["margin_pct"] == "25"
    )
    r = chat("DEMO-01，500张，30%定金，20天内生产，报价")
    check(
        "Deposit",
        r,
        r["state"].get("deposit_pct") == "30"
        and str(r["sheet"]["unit_price"]) == "22.94",
    )
    r = chat("DEMO-01 500张 20天内到货，报价")
    check(
        "Arrival",
        r,
        r["status"] == "clarify"
        and "deadline" not in r["state"]
        and r["state"].get("arrival_days") == 20,
    )
    r = selling.negotiate(
        dict(
            sku="DEMO-01",
            quantity=500,
            offer="22",
            deadline=20,
            margin_pct=25,
            message="500张，每张22美元，不能增加数量，不能延期，20天内生产",
            use_model=model,
        )
    )
    check("Non-negotiable terms", r, len(r["rows"]) == 1 and r["choice"] == "base")
    a = chat("DEMO-01 500张 20天生产，哪家最快")
    r = chat("改成600张，其他条件不变，继续报价", a["thread"])
    check(
        "Multi-turn priority",
        r,
        a["state"]["factory"] == r["state"]["factory"] == "E"
        and r["sheet"]["quantity"] == 600,
    )
    for name, q, plan, metric in [
        ("Total", "最近三个月销售额一共多少？", "summary", "revenue"),
        ("Volume", "近6个月哪个国家销量最高？", "markets", "qty"),
        ("Repeat buyers", "近3个月复购率是多少？", "repeat_rate", "repeat_rate"),
    ]:
        r = insights.report(dict(question=q, use_model=model))
        with storage.connect() as db:
            values = db.execute(
                "SELECT SUM(revenue), SUM(qty), COUNT(*) FROM sales WHERE day BETWEEN ? AND ? GROUP BY "
                + ("market" if metric == "qty" else "client"),
                (r["start"], r["end"]),
            ).fetchall()
        expected = {
            "revenue": sum(v[0] for v in values),
            "qty": max(v[1] for v in values),
            "repeat_rate": round(100 * sum(v[2] >= 2 for v in values) / len(values), 2),
        }
        check(
            name, r, r["plan"] == plan and r["rows"][0].get(metric) == expected[metric]
        )
    r = chat(
        "DEMO-01，500张，20天内生产，发往洛杉矶，含运费每张25美元，目标毛利率25%，报价。"
    )
    check(
        "Freight",
        r,
        r["status"] == "shipping"
        and all(x in r["note"] for x in ("10,200.00", "18.40%", "27.20")),
    )
    print(f"Passed {sum(passed)}/{len(passed)}")
    if not all(passed):
        raise SystemExit(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--local", action="store_true")
    args = parser.parse_args()
    with (
        tempfile.TemporaryDirectory() as folder,
        local_server() if args.local else nullcontext(),
    ):
        storage.DB = Path(folder) / "eval.db"
        storage.init()
        evaluate(args.local)
