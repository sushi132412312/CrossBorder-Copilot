"""Procurement approval, routing, streaming trace, revalidation and document safety."""

import base64
import io
import tempfile
import unittest
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from pypdf import PdfReader

import documents
import sourcing
import storage
from copilot import ROOT, parse_rules
from document_readers import inquiry
from knowledge import Knowledge
from quotation import pdf

SINGLE = "DEMO-01 500 张，20 天内生产，25% 毛利率"
BATCH = "DEMO-01 500 张，DEMO-02 300 张，20 天生产，毛利率25%，CIF Los Angeles"


class ProcurementTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        switch = patch.object(storage, "DB", Path(tmp.name) / "test.db")
        switch.start()
        self.addCleanup(switch.stop)
        storage.init()
        self.kb = Knowledge(vectors=False, imports=documents.passages)
        upload = dict(
            kind="offers",
            name="demo.pdf",
            content=base64.b64encode(
                (ROOT / "data/supplier-example.pdf").read_bytes()
            ).decode(),
        )
        documents.commit(
            dict(
                upload, expected=documents.preview(upload)["expected"], selected="0,1,2"
            )
        )
        self.expiry = (date.today() + timedelta(days=2)).isoformat()

    def review(self, status="approved", key=1, **kw):
        row = next(r for r in documents.records("offers") if r["id"] == key)
        body = dict(
            id=key,
            revision=row["revision"],
            status=status,
            note="checked sample",
            expiry=self.expiry,
        )
        return documents.review_offer({**body, **kw})

    def task(self, text=SINGLE, source="all", **kw):
        return sourcing.start(dict(message=text, source=source, **kw))

    def test_inquiry_currency_and_conditions(self):
        for price in ["USD 25 per rug", "$25 each", "25 USD"]:
            text = f"Please quote 500 beige polyester rugs 160x230 cm, CIF Los Angeles. Production within 20 days. Target {price}."
            f = inquiry(dict(text=text))["fields"]
            self.assertEqual(
                (f["offer"], f["lane"], f["deadline"], f["required_mode"]),
                ("25.00", "LAX", 20, "CIF"),
            )
            self.assertEqual(parse_rules(text)["quantity"], 500)
        self.assertNotIn("quantity", parse_rules("USD 50 per rug"))

    def test_unknown_vendor_wrong_sku_and_valid(self):
        for word in [
            "DEMO-01 Northwind 的交期",
            "DEMO-01 不存在的厂家 ZZZZZ",
            "DEMO-02 Oak Mills",
            "DEMO-01 未知公司",
            "Northwind 报价",
            "DEMO-01 Oak Mills West",
        ]:
            r = storage.chat(dict(message="查文档 " + word), self.kb)
            self.assertEqual(r["status"], "unknown", word)
        docs = self.kb.search("DEMO-01 oak mills 报价")
        self.assertEqual([r["supplier"] for r in docs], ["Oak Mills"])
        self.assertIn("待核实", docs[0]["text"])

    def test_approval_required_and_expiry_capped(self):
        self.assertEqual(self.task(source="verified")["status"], "clarify")
        self.review()
        task = self.task(source="verified")
        self.assertEqual(task["sheet"]["expiry"], self.expiry)
        self.assertEqual(task["sheet"]["total_price"], 11735)
        self.assertEqual(task["sheet"]["total_cost"], 8800)
        self.assertEqual(
            task["sheet"]["lines"][0]["chosen"]["source"], "demo.pdf · 第 1 页"
        )
        self.assertEqual(self.task()["sheet"]["total_cost"], 8600)
        self.assertEqual(Decimal(storage.catalog()[0]["unit_cost"]), Decimal("18"))
        self.assertIn("已核实", self.kb.search("Oak Mills")[0]["text"])

    def test_disable_and_stale_review(self):
        self.review()
        t = self.task(source="verified")
        with self.assertRaises(ValueError):
            self.review("disabled", revision=None)
        self.review("disabled")
        with self.assertRaises(ValueError):
            sourcing.confirm(t)
        self.assertEqual(len(documents.registry()["events"]), 2)
        self.assertFalse(self.kb.search("Oak Mills"))
        self.assertTrue(
            next(
                r
                for r in documents.compare(dict(sku="DEMO-01", quantity=500))
                if r["supplier"] == "Oak Mills"
            )["reasons"]
        )

    def test_expiry_and_bad_inputs(self):
        for kw in [
            dict(note=""),
            dict(expiry="2020-01-01"),
            dict(expiry=None),
            dict(status="unknown"),
        ]:
            with self.assertRaises(ValueError):
                self.review(**kw)
        self.review()
        with storage.connect() as db:
            db.execute("UPDATE offer_reviews SET expiry='2020-01-01'")
        self.assertFalse(self.kb.search("DEMO-01 Oak Mills"))
        self.assertEqual(self.task(source="verified")["status"], "clarify")

    def test_batch_math_and_confirmation_snapshot(self):
        t = self.task(BATCH)
        s = t["sheet"]
        self.assertEqual(
            (s["total_cost"], s["total_price"], s["gross_profit"]), (19008, 25345, 6337)
        )
        self.assertEqual(s["shipping"]["origin"], 100)
        saved = sourcing.confirm(t)
        storage.update(dict(sku="DEMO-01", unit_cost="18.50", moq=100))
        self.assertEqual(sourcing.confirm(t), saved)
        self.assertEqual(len(sourcing.history()), 1)
        self.assertFalse(storage.quotes())

    def test_stale_price_and_no_client_price_override(self):
        t = self.task()
        storage.update(dict(sku="DEMO-01", unit_cost="18.99", moq=100))
        with self.assertRaises(ValueError):
            sourcing.confirm(dict(id=t["id"], total_price=1))
        fresh = self.task()
        self.assertNotEqual(
            sourcing.confirm(dict(id=fresh["id"], total_price=1))["sheet"][
                "total_price"
            ],
            "1",
        )

    def test_trace_and_replan(self):
        events = []
        t = sourcing.start(
            dict(
                message="DEMO-01 500 张，发往洛杉矶，含运费，22 天内到港，毛利率 25%。"
            ),
            events.append,
        )
        self.assertEqual(t["sheet"]["shipping"]["mode"], "AIR")
        self.assertIn("replan", [s["tool"] for s in t["steps"]])
        self.assertEqual(len(events), 2 * len(t["steps"]))
        self.assertEqual(events[0]["state"], "running")
        self.assertEqual(events[-1]["state"], "done")
        self.assertEqual(
            self.task(SINGLE + "，CIF Los Angeles，22 天内到港")["status"], "clarify"
        )

    def test_retry_and_rule_fallback(self):
        with (
            patch("sourcing.model_available", return_value=True),
            patch("agent.choose", side_effect=TimeoutError) as choose,
        ):
            r = self.task(use_model=True)
            self.assertEqual(choose.call_count, 2)
            self.assertTrue(r["steps"][1]["fallback"])
            self.assertEqual(r["sheet"]["total_cost"], 8600)

    def test_model_preference_and_explicit_override(self):
        with (
            patch("sourcing.model_available", return_value=True),
            patch("agent.choose", return_value=("fastest", dict(total_tokens=42))),
        ):
            r = self.task(use_model=True)
            self.assertEqual(r["tokens"], 42)
            self.assertEqual(r["sheet"]["lines"][0]["chosen"]["id"], "E")
            self.assertEqual(
                self.task(SINGLE + "最低成本", use_model=True)["sheet"]["total_cost"],
                8600,
            )

    def test_no_partial_quotes(self):
        for text in [
            "DEMO-01 80 张",
            "DEMO-01 500 张，DEMO-02",
            "DEMO-01 200张，DEMO-01 500 张",
            "DEMO-01 500张，DEMO-99 400张",
            SINGLE + " 发往巴黎",
            SINGLE + " DDP Tokyo",
            SINGLE + " 30% 毛利率",
            SINGLE + "，DEMO-02 100张，USD 25",
            SINGLE + "，DEMO-02 10 张",
        ]:
            t = self.task(text)
            self.assertEqual(t["status"], "clarify", text)
            self.assertNotIn("sheet", t)
            with self.assertRaises(ValueError):
                sourcing.confirm(t)

    def test_buyer_document_and_draft(self):
        self.review()
        t = self.task(source="verified")
        saved = sourcing.confirm(t)
        binary = pdf(dict(saved["sheet"], id=t["id"]))
        reader = PdfReader(io.BytesIO(binary))
        self.assertEqual(len(reader.pages), 1)
        text = reader.pages[0].extract_text()
        for copy in (text, saved["sheet"]["draft"]):
            self.assertIn("11,735.00", copy)
            for term in [
                "17.60",
                "Oak Mills",
                "demo.pdf",
                "8,800.00",
                "margin",
                "cost",
                "profit",
            ]:
                self.assertNotIn(term, copy)
        self.assertIn("DEMO-01", text)

    def test_maximum_items(self):
        msg = "，".join(f"DEMO-{i:02} 500 张" for i in [1, 2, 3, 4, 6, 7, 8, 9])
        t = self.task(msg)
        self.assertEqual(len(t["sheet"]["lines"]), 8)
        self.assertEqual(self.task(msg + "，DEMO-10 500 张")["status"], "clarify")

    def test_offer_boundaries(self):
        self.review(key=3)
        self.assertEqual(self.task(source="verified")["status"], "clarify")
        self.assertEqual(
            self.task("DEMO-01 600 张，12 天内生产", "verified")["sheet"]["total_cost"],
            5520,
        )
        self.assertEqual(
            self.task("DEMO-01 600 张，11 天内生产", "verified")["status"], "clarify"
        )
