"""Non-destructive V2 tool evaluation. No application server or persistent DB required."""

import argparse
import tempfile
from contextlib import nullcontext
from decimal import Decimal
from pathlib import Path

import storage
from knowledge import Knowledge
from local_model import local_server


def evaluate(use_model):
    kb = Knowledge()
    if use_model and kb.engine != "MiniLM":
        raise SystemExit("Run python install_search.py before the full evaluation.")
    tests = [
        (
            "采购 500 张米色涤纶地毯，160×230 cm，20 天内生产完成，帮我比价。",
            "compared",
            lambda r: r["state"]["factory"] == "C" and r["sheet"]["total_cost"] == 8600,
        ),
        ("按 30% 毛利率报价", "quoted", lambda r: r["sheet"]["total_price"] == 12290),
        (
            "改成 80 张",
            "below_moq",
            lambda r: "sheet" not in r and "surcharge" in r["drafts"]["supplier"],
        ),
        (
            "羊毛和涤纶有什么区别？",
            "answered",
            lambda r: r["sources"][0]["id"] == "M01",
        ),
        ("Is this rug fire certified?", "unknown", lambda r: not r["sources"]),
        ("换成 DEMO-05，60 张报价", "need_cost", lambda r: "sheet" not in r),
        ("帮我找一款米色涤纶地毯", "clarify", lambda r: len(r["candidates"]) > 1),
        (
            "160×230 cm，100 张",
            "quoted",
            lambda r: r["sheet"]["unit_price"] == Decimal("24.00"),
        ),
        (
            "We need 150 gray polyester rugs, each 160 cm wide and 230 cm long.",
            "quoted",
            lambda r: (
                r["state"]["sku"] == "DEMO-04"
                and r["sheet"]["total_price"] == Decimal("3700.50")
            ),
        ),
    ]
    for model in [False, True] if use_model else [False]:
        session = None
        passed = 0
        print("Qwen + rules" if model else "Rules", kb.engine, flush=True)
        for i, (text, status, check) in enumerate(tests, 1):
            if i == len(tests):
                session = None
            r = storage.chat(dict(message=text, thread=session, use_model=model), kb)
            session = r["thread"]
            trace = r["trace"]
            ok = r["status"] == status and check(r)
            if model:
                ok = (
                    ok
                    and any(t.get("tokens") for t in trace)
                    and not any(t["tool"] == "rules_fallback" for t in trace)
                )
            print(
                i,
                r["status"],
                "PASS" if ok else "MISS",
                round(sum(t["ms"] for t in trace)),
                "ms",
                [t["tool"] for t in trace],
                flush=True,
            )
            passed += int(ok)
        print(f"Matched expectations: {passed}/{len(tests)}", flush=True)
        if passed < len(tests) - (0 if model else 1):
            raise SystemExit(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--local", action="store_true")
    args = parser.parse_args()
    with (
        tempfile.TemporaryDirectory() as folder,
        local_server() if args.local else nullcontext(),
    ):
        storage.DB = Path(folder) / "eval.sqlite3"
        storage.init()
        evaluate(args.local)
