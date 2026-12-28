import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

import crm
import insights
import selling
import storage


class SalesTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        change = patch.object(storage, "DB", Path(tmp.name) / "test.sqlite3")
        change.start()
        self.addCleanup(change.stop)
        storage.init()
        self.req = dict(
            sku="DEMO-01", quantity=500, deadline=20, margin_pct=25, offer="22"
        )
        self.client = crm.profile(dict(name="Example Buyer", market="英国"))["id"]

    def save(self, kind="extend", linked=True):
        r = next(o for o in selling.negotiate(self.req)["rows"] if o["kind"] == kind)
        return selling.save_offer(
            dict(
                **self.req,
                kind=kind,
                client=self.client if linked else None,
                expected_price=r["price"],
                expected_qty=r["qty"],
                expected_gross=r["gross"],
                factory=r["factory"]["id"],
            )
        )["id"]

    def test_seed_is_repeatable_and_idempotent(self):
        book = insights.report({})
        self.assertEqual(book["summary"]["orders"], 1000)
        self.assertEqual(book["summary"]["buyers"], 200)
        self.assertEqual(len(book["markets"]), 10)
        self.assertEqual(len(book["trend"]), 12)
        storage.init()
        self.assertEqual(book, insights.report({}))

    def test_additive_migration(self):
        a = storage.price(
            dict(
                sku="DEMO-01",
                quantity=100,
                margin_pct=25,
                factory="A",
                expected_price="24.00",
                expected_cost="1800.00",
            ),
            True,
        )
        storage.init()
        self.assertEqual(storage.quotes(a["id"])[0]["total_price"], "2400.00")
        self.assertEqual(crm.details(dict(id=self.client))["orders"], [])

    def test_customer_history(self):
        crm.profile(
            dict(
                id=self.client,
                name="Example Buyer",
                market="英国",
                stage="待寄样",
                note="Ask for samples",
                due=date.today().isoformat(),
            )
        )
        card = crm.details(dict(id=self.client))
        self.assertIn("Ask for samples", card["events"][0]["entry"])
        self.assertIn("sample", card["draft"])
        self.assertEqual(len(card["events"]), 2)

    def test_quote_can_only_be_linked_once(self):
        q = self.save(linked=False)
        data = dict(id=self.client, quote=q)
        crm.link(data)
        with self.assertRaises(ValueError):
            crm.link(dict(id=1, quote=q))
        with self.assertRaises(ValueError):
            crm.close_sale(dict(id=1, quote=q))

    def test_counteroffer_math(self):
        a, b, c = selling.negotiate(self.req)["rows"]
        self.assertEqual(
            [a["margin"], b["margin"], c["margin"]], ["21.82", "25.00", "28.45"]
        )
        self.assertFalse(a["meets"])
        self.assertEqual(a["price"], Decimal("22.94"))
        self.assertEqual(b["deadline"], 25)
        self.assertEqual(c["qty"], 1000)
        self.assertNotIn("profit", a["draft"].lower())
        self.assertNotIn("17.20", a["draft"])

    def test_quote_floor_and_acceptance(self):
        q = storage.quotes(self.save("base"))[0]
        self.assertEqual(q["unit_price"], "22.94")
        self.assertEqual(q["total_price"], "11470.00")
        self.assertEqual(q["gross_profit"], "2870.00")
        q = storage.quotes(self.save("volume"))[0]
        self.assertEqual(q["total_price"], "22000.00")
        self.assertEqual(q["gross_profit"], "6260.00")

    def test_bad_offer_rejected(self):
        for field, bad in [
            ("offer", "0"),
            ("offer", "NaN"),
            ("offer", "-25"),
            ("margin_pct", 100),
            ("quantity", 0),
            ("sku", "DEMO-05"),
            ("message", "offer $22 for 50 units"),
            ("message", "USD 23"),
            ("message", "EUR 22"),
            ("message", "$22 or $21"),
            ("message", "$22 total"),
        ]:
            with self.subTest(field=field, bad=bad):
                with self.assertRaises(ValueError):
                    selling.negotiate({**self.req, field: bad})

    def test_price_extraction(self):
        for text in ["offer $22 per unit", "22 美元", "USD 22.00", "22 USD"]:
            self.assertEqual(selling.parse_price(text, None), Decimal("22.00"))

    def test_ambiguous_dollars_and_negative_offers(self):
        for text in ["CAD $22", "AU$22", "$-22", "-22 美元"]:
            with self.assertRaises(ValueError):
                selling.parse_price(text, "22")

    def test_listing_fallback_emphasis(self):
        r = selling.listing(dict(sku="DEMO-01", brief="请突出颜色"))
        self.assertTrue(r["title"].startswith("Beige"))

    def test_changed_price_rejected(self):
        with self.assertRaises(ValueError):
            selling.save_offer(
                dict(
                    **self.req,
                    kind="extend",
                    expected_price="16",
                    expected_qty=500,
                    expected_gross="2750.00",
                    factory="B",
                )
            )
        self.assertFalse(storage.quotes())

    def test_win_updates_ledger_once(self):
        old = insights.report({})["summary"]
        q = self.save()
        self.assertEqual(old, insights.report({})["summary"])
        data = dict(id=self.client, quote=q)
        crm.close_sale(data)
        with self.assertRaises(ValueError):
            crm.close_sale(data)
        new = insights.report({})["summary"]
        self.assertEqual(new["orders"], 1001)
        self.assertEqual(new["revenue"] - old["revenue"], 1100000)
        self.assertEqual(new["gross"] - old["gross"], 275000)
        self.assertEqual(crm.details(data)["orders"][0]["quote"], q)

    def test_expired_cannot_win(self):
        q = self.save()
        with storage.connect() as db:
            db.execute("UPDATE quotes SET expiry='2000-01-01' WHERE id=?", (q,))
        with self.assertRaises(ValueError):
            crm.close_sale(dict(id=self.client, quote=q))

    def test_simultaneous_confirmations_count_once(self):
        args = dict(id=self.client, quote=self.save())

        def submit(_):
            try:
                crm.close_sale(args)
                return True
            except ValueError as exc:
                self.assertIn("不能重复", str(exc))
                return False

        with ThreadPoolExecutor(max_workers=6) as pool:
            self.assertEqual(sum(pool.map(submit, range(6))), 1)
        self.assertEqual(insights.report({})["summary"]["orders"], 1001)

    def test_invalid_client_rolls_back_offer(self):
        self.client = 999999
        with self.assertRaises(ValueError):
            self.save()
        self.assertEqual(storage.quotes(), [])

    def test_counteroffer_ambiguous_units(self):
        for m in [
            "800 beige polyester rugs at $22",
            "800 carpets at USD 22",
            "Qty: 600 at $22",
            "$22.00/㎡",
            "$22 per square meter",
            "500 units at $22,50",
            "20.5 days at $22",
            "1.500 units at $22",
        ]:
            with self.subTest(message=m), self.assertRaises(ValueError):
                selling.negotiate(dict(self.req, message=m))
        self.assertEqual(
            selling.parse_price("$22 or USD 22.00", None), Decimal("22.00")
        )

    def test_conflicting_buyer_specification(self):
        for m in [
            "500 wool rugs at $22",
            "DEMO-03 at USD 22",
            "蓝色地毯 500 张，22 美元",
            "$22 for 500 rugs 120x180cm",
        ]:
            with self.subTest(message=m), self.assertRaises(ValueError):
                selling.negotiate(dict(self.req, message=m))
        m = "500 beige polyester rugs at $22 per rug, 160 x 230 cm"
        self.assertEqual(
            selling.negotiate(dict(self.req, message=m))["rows"][0]["qty"], 500
        )
        data = dict(self.req, quantity=1000, message="1,000 rugs at USD 22 per rug")
        self.assertEqual(selling.negotiate(data)["rows"][0]["qty"], 1000)

    def test_unsupported_scope_is_explicit(self):
        for q in [
            "巴西近3个月销售额",
            "sales in Brazil",
            "sales in India",
            "上半年营收",
            "3月销售额",
            "美国和英国销售额",
            "DEMO-01销售趋势",
            "今年销售额",
            "近3个月与近6个月销售趋势",
        ]:
            with self.subTest(question=q), self.assertRaises(ValueError):
                insights.report(dict(question=q))

    def test_market_aliases_and_dates(self):
        self.assertEqual(
            insights.report(dict(question="US sales in the last three months"))[
                "months"
            ],
            3,
        )
        for name, country in [
            ("US", "美国"),
            ("U.K.", "英国"),
            ("USA", "美国"),
            ("United States", "美国"),
            ("Australia", "澳大利亚"),
        ]:
            r = insights.report(
                dict(question=f"sales in the {name} in the last 3 months")
            )
            self.assertEqual((r["market"], r["months"]), (country, 3))
            self.assertEqual(
                r["summary"], insights.report(dict(market=country, months=3))["summary"]
            )

    def test_ranking_uses_requested_metric(self):
        for question, key, descending in [
            ("毛利率最高的国家", "margin", True),
            ("哪个产品利润最高", "gross", True),
            ("客户订单数排名", "orders", True),
            ("毛利率最低的国家", "margin", False),
        ]:
            r = insights.report(dict(question=question))
            self.assertEqual(r["sort_key"], key)
            values = [row[key] for row in r["rows"]]
            self.assertGreater(len(values), 1)
            self.assertEqual(values, sorted(values, reverse=descending))

    def test_total_matches_every_market_and_month(self):
        for months in (1, 3, 6, 12):
            r = insights.report(dict(months=months))
            for key in ("orders", "revenue", "cost", "gross", "qty"):
                for breakdown in ("markets", "trend"):
                    self.assertEqual(
                        sum(row[key] for row in r[breakdown]), r["summary"][key]
                    )

    def test_analysis(self):
        a = insights.report(dict(question="近三个月哪个国家销售额最高？"))
        self.assertEqual(a["months"], 3)
        self.assertEqual(sum(r["revenue"] for r in a["rows"]), a["summary"]["revenue"])
        b = insights.report(dict(question="美国近6个月毛利率低的产品"))
        self.assertEqual(b["market"], "美国")
        self.assertTrue(b["rows"])
        self.assertTrue(all(r["margin"] < 25 for r in b["rows"]))
        c = insights.report(dict(question="哪些客户值得优先跟进复购？"))
        self.assertTrue(
            all(3 <= r["rfm"] <= 15 and r["orders"] >= 2 for r in c["rows"])
        )

    def test_read_only_queries(self):
        for q in [
            "DELETE FROM sales",
            "去年营收",
            "近9个月销售",
            "近两个月销售额",
            "上季度毛利",
            "select revenue; DROP TABLE sales",
            "预测下个月利润",
        ]:
            with self.assertRaises(ValueError):
                insights.report(dict(question=q))
        self.assertEqual(insights.report({})["summary"]["orders"], 1000)

    def test_listing(self):
        r = selling.listing(dict(sku="DEMO-03", brief="certified waterproof"))
        self.assertIn("Wool", r["title"])
        self.assertNotIn("waterproof", str(r))
        self.assertNotIn("48.00", str(r))
        self.assertNotIn(
            "minimum",
            selling.listing(dict(sku="DEMO-01", platform="Retail"))["description"],
        )
