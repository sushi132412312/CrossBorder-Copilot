"""V3.4 acceptance checks with an isolated supplier registry."""

import base64
import io
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch
import documents
import vision
from PIL import Image
from document_readers import inquiry
import sourcing
import storage
from copilot import ROOT
from knowledge import Knowledge

ONE = "DEMO-01 500 张，20 天内生产，"
TWO = "DEMO-01 500 张，DEMO-02 150 张，20 天内生产，"


class Acceptance(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        switch = patch.object(storage, "DB", Path(tmp.name) / "demo.db")
        switch.start()
        self.addCleanup(switch.stop)
        storage.init()
        b = dict(
            kind="offers",
            name="demo.pdf",
            content=base64.b64encode(
                (ROOT / "data/supplier-example.pdf").read_bytes()
            ).decode(),
        )
        documents.commit(
            dict(b, expected=documents.preview(b)["expected"], selected="0,1,2")
        )
        documents.review_offer(
            dict(
                id=1,
                status="approved",
                expiry=(date.today() + timedelta(days=2)).isoformat(),
                note="Synthetic test",
            )
        )
        self.kb = Knowledge(vectors=False, imports=documents.passages)

    def run_task(self, text):
        return sourcing.start(dict(message=text))

    def blocked(self, text):
        t = self.run_task(text)
        self.assertEqual(t["status"], "clarify", text)
        self.assertNotIn("sheet", t)
        with self.assertRaises(ValueError):
            sourcing.confirm(t)
        return t

    def test_vendor(self):
        for phrase in [
            "只允许 Oak Mills 供货",
            "指定供应商：Oak Mills",
            "only use Oak Mills",
            "必须由 Oak Mills 供货",
        ]:
            task = self.run_task(ONE + phrase)
            self.assertEqual(
                sourcing.confirm(task)["sheet"]["lines"][0]["chosen"]["name"],
                "Oak Mills",
            )
        for phrase in [
            "必须由 Northwind 供货",
            "只允许 Lake Textiles 供货",
            "指定：松原地毯，排除松原地毯",
        ]:
            self.blocked(ONE + phrase)
        self.assertNotEqual(
            self.run_task(ONE + "排除松原地毯")["sheet"]["lines"][0]["chosen"]["id"],
            "C",
        )

    def test_budget(self):
        msg = ONE + "CIF Los Angeles，最低毛利率25%，"
        for phrase in [
            "每张绝对不能超过 USD 25",
            "最高单价25美元",
            "总预算 $12,500",
            "maximum unit price USD 25",
            "total budget USD 12500",
        ]:
            task = self.blocked(msg + phrase)
            self.assertTrue(task["alternatives"])
        self.assertEqual(
            self.run_task(msg + "每张最高 27.20 美元")["sheet"]["total_price"], 13600
        )
        self.assertEqual(
            self.run_task(msg + "目标单价 USD 25")["sheet"]["total_price"], 13600
        )
        self.blocked(TWO + "总预算 16000 美元")

    def test_no_silent_mode_change(self):
        for limit in ["只能海运", "禁止空运", "no air freight", "sea only", "必须 CIF"]:
            self.blocked(ONE + limit + "，发往洛杉矶，含运费，22 天内到港")
        self.assertEqual(
            self.run_task(ONE + "只能海运，发往洛杉矶，含运费，40 天内到港")["sheet"][
                "shipping"
            ]["mode"],
            "CIF",
        )
        self.blocked(ONE + "只能海运，必须空运，洛杉矶")

    def test_same_factory(self):
        for phrase in ["两款必须同一家工厂生产", "同厂采购", "same supplier"]:
            s = self.run_task(TWO + phrase)["sheet"]
            self.assertEqual({r["chosen"]["id"] for r in s["lines"]}, {"A"})
            self.assertEqual(s["total_cost"], 12870)
        self.blocked(TWO + "同厂采购，排除禾川织造，排除宜锦工坊")

    def test_natural_queries(self):
        for q in [
            "查文档 DEMO-01 Oak Mills 的报价是否还在有效期内？",
            "查文档 DEMO-01 Oak Mills 的最低起订量是多少？",
            "What is the current lead time for DEMO-01 from Oak Mills?",
        ]:
            self.assertEqual([d["supplier"] for d in self.kb.search(q)], ["Oak Mills"])
            self.assertFalse(self.kb.search(q.replace("Oak Mills", "Northwind")))

    def test_reverse_order(self):
        t = self.run_task(
            "Please quote 500 units of DEMO-01 and 300 units of DEMO-02 at 25% margin."
        )
        self.assertEqual([r["quantity"] for r in t["sheet"]["lines"]], [500, 300])

    def test_photo_search(self):
        self.assertEqual(len(vision.search({})["matches"]), 30)
        blob = vision.photo("DEMO-01")
        payload = dict(content=base64.b64encode(blob).decode())
        matches = vision.search(payload)["matches"]
        self.assertEqual(len(matches), 5)
        self.assertEqual(matches[0]["sku"], "DEMO-01")
        filtered = vision.search(dict(payload, query="米色 涤纶 160×230 菱格"))
        self.assertEqual([r["sku"] for r in filtered["matches"]], ["DEMO-01"])
        self.assertEqual(vision.search(dict(payload, query="888x888"))["matches"], [])
        original = vision.photo("DEMO-03")
        vision.bind(dict(payload, sku="DEMO-03"))
        self.assertNotEqual(vision.photo("DEMO-03"), original)
        self.assertIn("DEMO-03", [r["sku"] for r in vision.search(payload)["matches"]])
        vision.bind(dict(sku="DEMO-03", restore=True))
        self.assertEqual(vision.photo("DEMO-03"), original)
        for args in [
            dict(content="!"),
            dict(query="100 张"),
            dict(content="AAAA"),
            dict(query="黑色"),
        ]:
            with self.assertRaises(ValueError):
                vision.search(args)

    def test_ocr(self):
        # Same pixels on all platforms. The source PDF uses unembedded Helvetica.
        with Image.open(ROOT / "data/supplier-scan.png") as raster:
            im = raster.convert("RGB")
        for ext in ("PNG", "PDF"):
            out = io.BytesIO()
            im.save(out, format=ext, resolution=144, quality=96)
            payload = dict(
                content=base64.b64encode(out.getvalue()).decode(),
                kind="offers",
                name="scan." + ext,
            )
            if ext == "PNG":
                self.assertIn("DEMO-01", vision.screenshot(payload)["text"])
            row = documents.preview(payload)["rows"][0]
            self.assertTrue(row["ocr"])
            self.assertIn("warning", row, (ext, row))
            self.assertIn("OCR", row["warning"])
            self.assertEqual(
                (
                    row["supplier"],
                    row["sku"],
                    float(row["unit_cost"]),
                    row["moq"],
                    row["days"],
                ),
                ("Oak Mills", "DEMO-01", 17.6, 100, 18),
            )

    def test_chat_and_email(self):
        q = "What is the current lead time for DEMO-01 from Oak Mills?"
        self.assertEqual(
            storage.chat(dict(message=q), self.kb)["sources"][0]["supplier"],
            "Oak Mills",
        )
        self.assertEqual(
            storage.chat(dict(message=ONE + "最高单价 USD 15"), self.kb)["status"],
            "clarify",
        )
        cleaned = inquiry(dict(text=ONE + "只能海运，buyer@example.com"))["restricted"]
        self.assertNotIn("@", cleaned)
        self.assertIn("只能海运", cleaned)
        for text, key in [
            ("可以寄样吗", "M02"),
            ("几张起批", "P01"),
            ("遇到瑕疵怎么办", "P05"),
        ]:
            self.assertEqual(self.kb.search(text)[0]["id"], key)

    def test_confirm_rechecks_request(self):
        task = self.run_task(ONE + "最高单价 USD 30")
        task["message"] = ONE + "最高单价 USD 20"
        with storage.connect() as db:
            db.execute(
                "UPDATE tasks SET data=? WHERE id=?", (storage.encode(task), task["id"])
            )
        with self.assertRaises(ValueError):
            sourcing.confirm(task)

    def test_invalid_caps(self):
        self.blocked(ONE + "每张最多 20")
        self.blocked(ONE + "每张 20 美元以内")
        for clause in (
            "预算 EUR 20",
            "最高单价 USD 0",
            "最高单价 USD 23.451",
            "最高单价 USD 25，最高单价 USD 24",
        ):
            self.blocked(ONE + clause)
        self.blocked(ONE + "maximum unit price USD 20.")
