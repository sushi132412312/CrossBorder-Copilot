"""V3.1 commercial intent, summaries and freight snapshots on a disposable ledger."""

import io
import tempfile
import unittest
from decimal import Decimal as D
from pathlib import Path
from unittest.mock import patch

from pypdf import PdfReader

import crm
import insights
import logistics
import selling
import storage
from knowledge import Knowledge
from quotation import pdf


class CommercialTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        switch = patch.object(storage, "DB", Path(tmp.name) / "demo.db")
        switch.start()
        self.addCleanup(switch.stop)
        storage.init()
        self.kb = Knowledge(vectors=False)
        self.args = dict(
            sku="DEMO-01",
            quantity=500,
            deadline=20,
            margin_pct=25,
            lane="LAX",
            offer="25",
        )

    def chat(self, msg, t=None, **kw):
        return storage.chat(dict(message=msg, thread=t, **kw), self.kb)

    def save(self, mode="CIF", **kw):
        data = {**self.args, **kw}
        return logistics.save(
            dict(data, mode=mode, expected=logistics.estimate(data)["expected"])
        )["id"]

    def test_percentages_have_separate_roles(self):
        r = self.chat("DEMO-01 500张，100%涤纶，30%定金，20天内生产，报价")
        self.assertEqual(r["sheet"]["unit_price"], D("22.94"))
        self.assertEqual(r["state"]["deposit_pct"], "30")
        self.assertEqual(r["state"]["material_pct"], "100")
        self.assertEqual(r["state"]["margin_pct"], "25")
        r = self.chat(
            "500 beige 100% polyester rugs 160x230cm, 30% deposit, 28% margin"
        )
        self.assertEqual(r["state"]["quantity"], 500)
        self.assertEqual(r["state"]["margin_pct"], "28")
        self.assertEqual(r["state"]["deposit_pct"], "30")

    def test_ambiguous_rate_pauses(self):
        r = self.chat("DEMO-01 500张，30%")
        self.assertEqual(r["status"], "clarify")
        self.assertNotIn("sheet", r)
        r = self.chat("30%是毛利率", r["thread"])
        self.assertEqual(r["state"]["margin_pct"], "30")
        self.assertNotIn("sheet", self.chat("DEMO-01 500张 50%涤纶"))
        with self.assertRaises(ValueError):
            self.chat("DEMO-01 500张 10%折扣")

    def test_arrival_is_not_a_factory_limit(self):
        r = self.chat("DEMO-01 500张 20天内到货，报价")
        self.assertNotIn("deadline", r["state"])
        self.assertEqual(r["state"]["arrival_days"], 20)
        self.assertNotIn("sheet", r)
        r = self.chat("洛杉矶", r["thread"])
        self.assertEqual(r["status"], "clarify")
        self.assertIn("末端", r["note"])
        r = self.chat("改为20天内到港", r["thread"])
        self.assertEqual(r["status"], "shipping")
        self.assertIn("Air", r["note"])

    def test_followup_resolves_percentage(self):
        r = self.chat("DEMO-01 500张，30%")
        self.assertEqual(self.chat("是定金", r["thread"])["state"]["deposit_pct"], "30")

    def test_freight_included_excludes_fob(self):
        with self.assertRaises(ValueError):
            self.save(mode="FOB", required_mode="INCLUDED")
        self.assertTrue(self.save(required_mode="INCLUDED"))
        self.assertEqual(
            self.chat("DEMO-01 500张 CIF 洛杉矶 走空运")["status"], "clarify"
        )
        self.assertEqual(self.chat("DEMO-01 500张 DDP 洛杉矶")["status"], "clarify")

    def test_locks_are_saved(self):
        self.assertTrue(
            storage.quotes(self.save(fixed_qty=True))[0]["constraints"]["fixed_qty"]
        )

    def test_priority_survives_followup(self):
        r = self.chat("DEMO-01 500张 20天生产 哪家最快")
        t = r["thread"]
        self.assertEqual(
            self.chat("改成600张，其他条件不变，继续报价", t)["sheet"]["factory"]["id"],
            "E",
        )
        self.assertEqual(
            self.chat("改为最低成本比价", t)["sheet"]["factory"]["id"], "C"
        )
        self.assertEqual(self.chat("选择工厂A 报价", t)["sheet"]["factory"]["id"], "A")
        self.assertEqual(self.chat("改成700张", t)["sheet"]["factory"]["id"], "A")
        self.assertNotIn("priority", self.chat("换成 DEMO-04", t)["state"])

    def test_locked_conditions(self):
        r = self.chat("DEMO-01，500张，数量固定，20天生产，不能延期，报价")
        for text in ("改为700张", "改为25天生产"):
            self.assertEqual(self.chat(text, r["thread"])["status"], "clarify")
        self.assertEqual(
            self.chat("客户允许改量，改为600张", r["thread"])["sheet"]["quantity"], 600
        )

    def test_model_cannot_restore_forbidden_negotiation(self):
        for m in (
            "500张，每张22美元，不能增加数量，不能延期，20天内生产",
            "500 units at $22, 20 days production is a hard deadline, no quantity changes.",
        ):
            r = selling.negotiate(dict(self.args, offer="22", message=m))
            self.assertEqual([o["kind"] for o in r["rows"]], ["base"])
            self.assertEqual(r["choice"], "base")
        opts = selling.negotiate(dict(self.args, offer="22", fixed_qty=True))["rows"]
        self.assertEqual([o["kind"] for o in opts], ["base", "extend"])
        with self.assertRaises(ValueError):
            selling.negotiate(dict(self.args, message="USD 25 CIF Los Angeles"))

    def test_pinned_supplier_in_negotiation(self):
        r = selling.negotiate(dict(self.args, supplier="E", offer="22"))
        self.assertTrue(all(x["factory"]["id"] == "E" for x in r["rows"]))
        self.assertEqual(r["rows"][0]["margin"], "13.86")

    def test_analysis_totals_and_repeat_rate(self):
        r = insights.report(dict(question="最近三个月销售额一共多少？"))
        self.assertEqual(r["plan"], "summary")
        self.assertEqual(
            r["rows"][0]["revenue"], sum(v["revenue"] for v in r["markets"])
        )
        a = insights.report(dict(question="近3个月复购率是多少？"))
        self.assertEqual(a["plan"], "repeat_rate")
        with storage.connect() as db:
            counts = db.execute(
                "select count(*), sum(n>=2) from (select client,count(*) n from sales where day between ? and ? group by client)",
                (a["start"], a["end"]),
            ).fetchone()
        self.assertEqual(
            a["summary"]["repeat_rate"], round(100 * counts[1] / counts[0], 2)
        )
        self.assertEqual(
            insights.report(dict(question="哪些客户优先跟进复购"))["plan"], "repeat"
        )

    def test_quantity_ranking_and_empty_period(self):
        a = insights.report(dict(question="近6个月哪个国家销量最高？"))
        self.assertEqual(a["sort_key"], "qty")
        self.assertEqual(a["rows"][0]["qty"], max(m["qty"] for m in a["markets"]))
        with storage.connect() as db:
            db.execute("DELETE FROM sales")
        a = insights.report(dict(question="复购率"))
        self.assertIsNone(a["summary"]["repeat_rate"])
        self.assertFalse(a["rows"])

    def test_chat_to_freight(self):
        r = self.chat("500 张地毯，发往美国洛杉矶，包含运费，每张25美元能不能做？")
        self.assertEqual(r["status"], "clarify")
        r = self.chat("选择 DEMO-01，20天内生产", r["thread"])
        self.assertEqual(r["status"], "shipping")
        self.assertIn("18.40%", r["note"])
        self.assertNotIn("sheet", r)
        self.assertEqual(r["shipping_inputs"]["lane"], "LAX")
        self.assertEqual(self.chat("仅商品", r["thread"])["status"], "quoted")

    def test_separate_time_windows(self):
        r = self.chat(
            "DEMO-01 500张，20天生产，运输18天，40天内到港，CIF Los Angeles，USD 25"
        )
        self.assertEqual(
            [r["state"][k] for k in ("deadline", "transit_days", "arrival_days")],
            [20, 18, 40],
        )
        self.assertEqual(r["shipping_inputs"]["required_mode"], "CIF")
        self.assertEqual(self.chat("CIF 和 FOB 有什么区别？")["action"], "knowledge")

    def test_freight_costs(self):
        f, c, a = logistics.estimate(self.args)["rows"]
        self.assertEqual([f["total"], c["total"], a["total"]], [8950, 10200, 13550])
        self.assertEqual(
            (c["profit"], c["margin"], c["minimum"], c["elapsed"]),
            (2300, "18.40", D("27.20"), 36),
        )
        self.assertEqual(c["converted"], 73440)
        self.assertEqual(f["insurance"] + f["freight"], 0)
        self.assertEqual(a["insurance"], 0)
        self.assertEqual(c["insurance"], 50)

    def test_all_lanes_and_rounding(self):
        for lane in logistics.LANES:
            for n in (200, 499, 500, 999, 1000):
                for row in logistics.estimate(
                    dict(
                        self.args,
                        lane=lane,
                        quantity=n,
                        offer="",
                        fx="0.9234",
                        currency="EUR",
                    )
                )["rows"]:
                    self.assertGreaterEqual(row["revenue"] * D(".75"), row["total"])
                    self.assertLess(
                        (row["unit"] - D(".01")) * n * D(".75"), row["total"]
                    )
                    self.assertEqual(
                        row["total"],
                        sum(
                            row[k]
                            for k in (
                                "goods",
                                "packing",
                                "origin",
                                "freight",
                                "insurance",
                            )
                        ),
                    )
                    self.assertEqual(row["profit"], row["revenue"] - row["total"])

    def test_ineligible_and_tampered_inputs(self):
        for k, v in dict(
            offer="-1",
            quantity=80,
            deadline=2,
            lane="ZZZ",
            currency="XXX",
            fx="NaN",
            packing="-1",
            insurance=0,
            sea_days=-1,
            air="0",
            factory="B",
            margin_pct=100,
        ).items():
            with self.subTest(k=k), self.assertRaises(ValueError):
                logistics.estimate({**self.args, k: v})
        exp = logistics.estimate(self.args)["expected"]
        storage.update(dict(sku="DEMO-01", moq=100, unit_cost="19.00"))
        with self.assertRaises(ValueError):
            logistics.save(dict(self.args, mode="CIF", expected=exp))
        self.assertFalse(storage.quotes())

    def test_shipping_constraints_block_save(self):
        for kw in (
            dict(arrival_days=20),
            dict(transit_days=10),
            dict(arrival_scope="door"),
            dict(required_mode="AIR"),
        ):
            with self.assertRaises(ValueError):
                self.save(**kw)
        with self.assertRaises(ValueError):
            self.save(mode="FOB", arrival_days=45)
        self.assertTrue(self.save(mode="AIR", arrival_days=20))

    def test_snapshot_and_accounting(self):
        old = insights.report({})["summary"]
        q = self.save()
        self.assertEqual(old, insights.report({})["summary"])
        sheet = storage.quotes(q)[0]
        self.assertEqual(sheet["total_cost"], "10200.00")
        self.assertEqual(sheet["total_price"], "13600.00")
        self.assertEqual(sheet["gross_profit"], "3400.00")
        crm.link(dict(id=1, quote=q))
        crm.close_sale(dict(id=1, quote=q))
        new = insights.report({})["summary"]
        self.assertEqual(new["gross"] - old["gross"], 340000)
        self.assertEqual(new["revenue"] - old["revenue"], 1360000)

    def test_pdf_trade_scope_and_privacy(self):
        for mode, term in [
            ("CIF", "CIF Los Angeles"),
            ("FOB", "FOB Shanghai"),
            ("AIR", "Air to Los Angeles airport"),
        ]:
            sheet = storage.quotes(self.save(mode))[0]
            doc = PdfReader(io.BytesIO(pdf(sheet)))
            self.assertEqual(len(doc.pages), 1)
            text = doc.pages[0].extract_text()
            self.assertIn(term, text)
            for secret in [
                "17.20",
                "8,600",
                "10,200",
                "18.40%",
                "profit",
                "margin",
                "factory",
            ]:
                self.assertNotIn(secret, text.lower())
