"""Exercise both modes through a running local app, with no mocked responses."""
import argparse
import json
import statistics
import urllib.request


CASES = [
    ("Hi, we are looking for 80 beige polyester rugs, 160 × 230 cm. Can you confirm the MOQ, unit price and lead time?",
     25, "DEMO-01", "below_moq", None),
    ("客户想采购 200 张米色涤纶地毯，尺寸 160×230 cm，请报价。",
     40, "DEMO-01", "quoted", "6000.00"),
    ("I'm interested in beige wool rugs, 160 × 230 cm. Could you tell me the minimum order quantity and price per piece?",
     25, "DEMO-03", "need_quantity", None),
    ("Please quote 60 units of DEMO-05.", 25, "DEMO-05", "need_cost", None),
    ("We need 150 gray polyester rugs, each 160 cm wide and 230 cm long.",
     25, "DEMO-04", "quoted", "3700.50"),
]


def evaluate(port):
    base = f"http://127.0.0.1:{port}"
    with urllib.request.urlopen(base + "/health", timeout=5) as response:
        if not json.load(response).get("local"):
            raise SystemExit("Start app.py with --local first. This check never calls a cloud provider.")
    for use_model in (False, True):
        latencies = []
        passed = 0
        for i, (message, margin, sku, status, total) in enumerate(CASES, start=1):
            data = dict(message=message, margin_pct=margin, use_model=use_model)
            req = urllib.request.Request(base + "/chat", data=json.dumps(data).encode(),
                                         headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=60) as response:
                result = json.load(response)
            actual = ((result["product"] or {}).get("sku"), result["status"],
                      (result["quote"] or {}).get("total_price"))
            ok = actual == (sku, status, total)
            if use_model:
                inference = next(t for t in result["trace"] if t.get("model"))
                latencies.append(inference["ms"])
                ok = ok and bool(inference["usage"].get("total_tokens"))
            passed += int(ok)
            print(i, result["mode"], actual, "PASS" if ok else "MISS", flush=True)
        print(f"Matched expectations: {passed}/{len(CASES)}")
        if use_model:
            print("Median model latency (ms):", statistics.median(latencies))
            if passed != len(CASES):
                raise SystemExit(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    evaluate(parser.parse_args().port)
