import io
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from pypdf import PdfReader

import storage
from business import compare_suppliers, quote_sheet
from knowledge import Knowledge
from quotation import pdf


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        switch = patch.object(storage, "DB", Path(tmp.name) / "test.db")
        switch.start()
        self.addCleanup(switch.stop)
        storage.init()
        self.kb = Knowledge(vectors=False)
        self.p = storage.catalog()[0]

    def chat(self, text, thread=None, **kwargs):
        return storage.chat(dict(message=text, thread=thread, **kwargs), self.kb)

    def test_demo_inventory(self):
        rows = storage.catalog()
        self.assertEqual(len(rows), 30)
        self.assertEqual(len({(p["label"], p["dimensions"]) for p in rows}), 30)

    def test_compare_constrained_cost(self):
        rows = compare_suppliers(self.p, 500, 20)
        self.assertEqual(len(rows), 5)
        self.assertEqual([s["id"] for s in rows if s["eligible"]], ["C", "A", "E"])
        self.assertEqual(rows[0]["total"], 8600)
        self.assertEqual(compare_suppliers(self.p, 500, None)[0]["id"], "B")
        self.assertFalse(any(s["eligible"] for s in compare_suppliers(self.p, 500, 9)))

    def test_ineligible_factory_cannot_quote(self):
        for supplier in ("B", "D", "INVALID"):
            with self.assertRaises(ValueError):
                quote_sheet(self.p, 500, supplier, 25, 20)

    def test_tier_thresholds(self):
        for n, cost in [
            (499, "18.00"),
            (500, "17.64"),
            (999, "17.64"),
            (1000, "17.10"),
        ]:
            sheet = quote_sheet(self.p, n, "A", 25)
            self.assertEqual(sheet["factory"]["cost"], Decimal(cost))
            self.assertGreaterEqual(
                sheet["gross_profit"] / sheet["total_price"], Decimal(".25")
            )

    def test_catalog_eligibility_and_minimum_price_grid(self):
        for product in storage.catalog():
            moq = product["moq"]
            quantities = {
                1,
                moq - 1,
                moq,
                moq + 1,
                199,
                200,
                299,
                300,
                499,
                500,
                999,
                1000,
            }
            for qty in sorted(quantities - {0}):
                for days in [9, 10, 15, 18, 20, 25, None]:
                    for offer in compare_suppliers(product, qty, days):
                        valid = (
                            product["unit_cost"] is not None
                            and qty >= offer["moq"]
                            and (days is None or days >= offer["days"])
                        )
                        self.assertEqual(offer["eligible"], valid)
                        if not valid:
                            with self.assertRaises(ValueError):
                                quote_sheet(product, qty, offer["id"], 25, days)
                            continue
                        for pct in (0, 25, 30, "99.99"):
                            s = quote_sheet(product, qty, offer["id"], pct, days)
                            price = s["unit_price"]
                            self.assertEqual(s["total_price"], price * qty)
                            self.assertEqual(s["total_cost"], offer["cost"] * qty)
                            self.assertEqual(
                                s["gross_profit"], s["total_price"] - s["total_cost"]
                            )
                            # One cent lower must miss the target, even near 100%.
                            factor = 100 - Decimal(pct)
                            self.assertLess(
                                (price - Decimal(".01")) * factor, offer["cost"] * 100
                            )
                            self.assertGreaterEqual(price * factor, offer["cost"] * 100)

    def test_dialogue_memory_and_separation(self):
        a = self.chat("帮我找一款米色涤纶地毯")
        self.assertEqual(a["status"], "clarify")
        b = self.chat("160×230 cm，500 张，20 天内生产，帮我比价", a["thread"])
        self.assertEqual(b["state"]["factory"], "C")
        c = self.chat("按 30% 毛利率报价", a["thread"])
        self.assertEqual(c["sheet"]["total_price"], 12290)
        self.assertEqual(self.chat("改为 80 张", a["thread"])["status"], "below_moq")
        self.assertEqual(len(storage.history(a["thread"])), 4)
        self.assertEqual(self.chat("改为 80 张")["status"], "clarify")

    def test_switch_resets_conditions(self):
        t = self.chat("DEMO-03 200张 20天内按 30% 报价")["thread"]
        change = self.chat("换成 DEMO-04", t)
        self.assertEqual(change["status"], "need_quantity")
        for field in ("quantity", "deadline", "factory"):
            self.assertNotIn(field, change["state"])
        self.assertEqual(self.chat("帮我找一款米色涤纶地毯", t)["status"], "clarify")

    def test_delivery_constraint(self):
        a = self.chat("DEMO-01 500 张，5 天内比价")
        self.assertEqual(a["status"], "unavailable")
        self.assertNotIn("sheet", a)
        b = self.chat("取消期限，重新比价", a["thread"])
        self.assertEqual(b["state"]["factory"], "B")

    def test_fastest_vs_cheapest(self):
        for phrase in ("哪家生产最快", "fastest supplier"):
            r = self.chat("DEMO-01 500张 20天 " + phrase)
            self.assertEqual(r["offers"][0]["id"], "E")
            self.assertEqual(r["sheet"]["factory"]["days"], 10)
            self.assertIn("生产最快", r["note"])
            next_turn = self.chat("按30%毛利率报价", r["thread"])
            self.assertEqual(next_turn["sheet"]["factory"]["id"], "E")
        self.assertEqual(
            self.chat("DEMO-01 500 张 20 天内比价")["sheet"]["factory"]["id"], "C"
        )

    def test_numeric_inputs(self):
        self.assertEqual(self.chat("DEMO-01 1,000 张")["sheet"]["quantity"], 1000)
        for text in [
            "DEMO-01 500张 20.5天内",
            "DEMO-01 500张 -1天内",
            "DEMO-01 5,50张",
        ]:
            with self.subTest(message=text), self.assertRaises(ValueError):
                self.chat(text)

    def test_english_dimensions_without_model(self):
        r = self.chat("We need 150 gray polyester rugs, 230 cm long and 160 cm wide.")
        self.assertEqual(r["state"]["sku"], "DEMO-04")
        with self.assertRaises(ValueError):
            self.chat("160x230 cm, 100 cm wide and 230 cm long")

    def test_missing_cost_blocks_quote(self):
        a = self.chat("DEMO-05 60张")
        self.assertEqual(a["status"], "need_cost")
        with self.assertRaises(ValueError):
            quote_sheet(a["product"], 60, "A", 25)

    def test_knowledge_does_not_override_order(self):
        a = self.chat("DEMO-01 500张")
        b = self.chat("羊毛与涤纶有什么区别？", a["thread"])
        self.assertEqual(b["sources"][0]["id"], "M01")
        self.assertEqual(b["state"], a["state"])
        self.assertEqual(
            self.chat("Is this fire certified?", a["thread"])["status"], "unknown"
        )

    def test_catalog_edit_persists(self):
        storage.update(dict(sku="DEMO-01", moq=110, unit_cost="20.00"))
        storage.init()
        self.assertEqual(self.chat("DEMO-01 100 张")["status"], "below_moq")
        self.assertEqual(
            self.chat("DEMO-01 110 张")["sheet"]["unit_price"], Decimal("26.67")
        )
        for cost in ("-1", "0", "NaN", "infinity", "1.125"):
            with self.assertRaises(ValueError):
                storage.update(dict(sku="DEMO-01", moq=100, unit_cost=cost))

    def test_snapshot_pdf_and_stale_rejection(self):
        data = dict(
            sku="DEMO-01",
            quantity=500,
            factory="C",
            deadline=20,
            margin_pct=25,
            expected_price="22.94",
            expected_cost="8600.00",
        )
        key = storage.price(data, True)["id"]
        storage.update(dict(sku="DEMO-01", unit_cost="20.01", moq=100))
        with self.assertRaises(ValueError):
            storage.price(data, True)
        sheet = storage.quotes(key)[0]
        self.assertEqual(sheet["total_price"], "11470.00")
        doc = PdfReader(io.BytesIO(pdf(sheet)))
        self.assertEqual(len(doc.pages), 1)
        text = doc.pages[0].extract_text()
        for expected in ["11,470.00", "VERALOOM", "DEMO-01", "USD", "22.94"]:
            self.assertIn(expected, text)
        for private in ["margin", "profit", "8,600", "cost", "17.20", "factory"]:
            self.assertNotIn(private, text.lower())

    @patch("agent.model_available", return_value=True)
    @patch("agent.choose", side_effect=OSError)
    def test_bounded_fallback(self, choose, available):
        answer = self.chat("退换政策", use_model=True)
        self.assertEqual(answer["sources"][0]["id"], "P05")
        self.assertLessEqual(choose.call_count, 4)
        self.assertTrue(any(t["tool"] == "rules_fallback" for t in answer["trace"]))

    @patch.dict("os.environ", COPILOT_MODEL="unit-test", COPILOT_API_KEY="test")
    @patch("agent.choose", return_value=("compare_suppliers", {"total_tokens": 15}))
    def test_selected_tool(self, choose):
        a = self.chat("DEMO-01 500 张")
        b = self.chat("其他选择？", a["thread"], use_model=True)
        self.assertEqual(b["action"], "compare_suppliers")
        self.assertEqual(b["trace"][0]["tokens"], 15)
