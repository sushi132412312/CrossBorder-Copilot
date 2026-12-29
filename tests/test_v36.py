"""Release acceptance checks using temporary SQLite and fixed synthetic supplier data."""

import base64
from datetime import date, timedelta
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import storage, sourcing, documents, workflow, vision, preferences, logistics, visual_encoder
from PIL import Image, ImageOps
from copilot import ROOT

ONE = "DEMO-01 500 张，20 天内生产，毛利率25%，"
LA = ONE + "发往洛杉矶，含运费，"


class Release(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        switch = patch.object(storage, "DB", Path(temp.name) / "demo.sqlite3")
        switch.start()
        self.addCleanup(switch.stop)
        storage.init()

    def task(self, msg, **kw):
        return sourcing.start(dict(message=msg, **kw))

    def revision(self, text, initial=ONE + "成本优先"):
        return self.task(text, parent=self.task(initial)["id"], amend=True)

    def test_banned(self):
        self.assertEqual(
            self.task(ONE + "不允许松原地毯供货")["sheet"]["lines"][0]["chosen"]["id"],
            "A",
        )

    def test_pinned(self):
        self.assertEqual(
            self.task(ONE + "只考虑禾川织造")["sheet"]["lines"][0]["chosen"]["id"], "A"
        )

    def test_relative(self):
        self.assertEqual(self.revision("再加200张")["sheet"]["quantity"], 700)

    def test_percentage(self):
        self.assertEqual(self.revision("数量减少20%")["sheet"]["quantity"], 400)

    def test_comma(self):
        self.assertEqual(self.revision("改成1,000张")["sheet"]["quantity"], 1000)

    def test_replace(self):
        self.assertEqual(
            self.revision("单价上限改为26美元", ONE + "每张不能超过24美元")["limits"][
                "unit_cap"
            ],
            "26.00",
        )

    def test_arrival(self):
        s = self.task(LA + "最快到港，总预算 USD 19000")["sheet"]
        self.assertEqual(s["shipping"]["mode"], "AIR")
        self.assertEqual(s["total_price"], 18360)

    def offer(self):
        b = dict(
            kind="offers",
            name="demo.pdf",
            content=base64.b64encode(
                (ROOT / "data/supplier-example.pdf").read_bytes()
            ).decode(),
        )
        documents.commit(
            dict(b, expected=documents.preview(b)["expected"], selected="0")
        )
        documents.review_offer(
            dict(
                id=1,
                status="approved",
                expiry=(date.today() + timedelta(days=7)).isoformat(),
                note="Fixture",
            )
        )
        t = sourcing.confirm(self.task(ONE + "指定供应商 Oak Mills", source="verified"))
        ref = dict(task=t["id"], client=1)
        workflow.link(ref)
        return ref, t["sheet"]["lines"][0]["chosen"]["revision"]

    def test_withdrawn(self):
        ref, rev = self.offer()
        documents.review_offer(
            dict(id=1, revision=rev, status="disabled", note="Revoke")
        )
        with self.assertRaises(ValueError):
            workflow.win(ref)

    def test_current_approval(self):
        ref, _ = self.offer()
        workflow.win(ref)

    def test_renewal_requires_fresh_quote(self):
        ref, rev = self.offer()
        documents.review_offer(
            dict(
                id=1,
                revision=rev,
                status="approved",
                expiry=(date.today() + timedelta(days=9)).isoformat(),
                note="Renewal",
            )
        )
        with self.assertRaises(ValueError):
            workflow.win(ref)

    def test_cost_change(self):
        t = sourcing.confirm(self.task(ONE + "成本优先"))
        ref = dict(task=t["id"], client=1)
        workflow.link(ref)
        storage.update(dict(sku="DEMO-01", unit_cost="18.50", moq=100))
        with self.assertRaises(ValueError):
            workflow.win(ref)
        with storage.connect() as db:
            self.assertEqual(sourcing.get(db, t["id"])["sheet"], t["sheet"])

    def test_freight_change(self):
        t = self.task(LA + "最快到港")
        with storage.connect() as db, patch.dict(logistics.LANES["LAX"], air_days=99):
            self.assertTrue(workflow.risks(db, t["sheet"]))

    def test_fraction_rejected(self):
        with self.assertRaises(ValueError):
            self.revision("减少10%", ONE.replace("500", "501") + "成本优先")

    def test_zero_rejected(self):
        with self.assertRaises(ValueError):
            self.revision("减少500张")

    def test_multi_needs_sku(self):
        with self.assertRaises(ValueError):
            self.revision("追加20张", ONE + "DEMO-02 300 张")

    def test_multi_delta(self):
        s = self.revision("DEMO-02 追加20张", ONE + "DEMO-02 300 张")["sheet"]
        self.assertEqual([l["quantity"] for l in s["lines"]], [500, 320])

    def test_removal_guard(self):
        with self.assertRaises(ValueError):
            self.revision("取消单价上限", ONE + "最高单价 USD 24")

    def test_removal_preserves_other_limits(self):
        t = self.task(ONE + "最高单价 USD 24，总预算 USD 12000")
        edited = self.task("取消单价上限", parent=t["id"], amend=True, acknowledge=True)
        self.assertNotIn("unit_cap", edited["limits"])
        self.assertEqual(edited["limits"]["total_cap"], "12000.00")

    def test_restore_new_draft(self):
        a = self.task(ONE + "成本优先")
        b = self.task("追加20张", amend=True, parent=a["id"])
        c = self.task("恢复报价", parent=b["id"], restore=a["id"])
        self.assertEqual(c["sheet"]["quantity"], 500)
        self.assertEqual(c["flow"]["version"], 3)
        self.assertEqual(c["status"], "ready")

    def test_cross_series(self):
        a, b = self.task(ONE), self.task(ONE)
        with self.assertRaises(ValueError):
            self.task("恢复报价", parent=b["id"], restore=a["id"])

    def test_explicit_sea(self):
        s = self.task(LA + "最快到港，只能海运")["sheet"]
        self.assertEqual([r["mode"] for r in s["routes"]], ["CIF"])

    def test_production_objective(self):
        s = self.task(LA + "生产最快")["sheet"]
        self.assertEqual(s["shipping"]["mode"], "CIF")

    def test_frontier_is_nondominated(self):
        s = self.task(LA + "最快到港，总预算 USD 19000")["sheet"]
        rows = s["frontier"]
        self.assertEqual({r["mode"] for r in rows}, {"CIF", "AIR"})
        for a, b in zip(rows, rows[1:]):
            self.assertLess(a["elapsed"], b["elapsed"])
            self.assertGreater(float(a["cost"]), float(b["cost"]))
        self.assertTrue(all(float(r["total"]) <= 19000 for r in rows))

    def test_replan(self):
        t = self.task(LA + "20天内到港")
        self.assertIn("replan", [s["tool"] for s in t["steps"]])
        self.assertEqual(t["sheet"]["shipping"]["mode"], "AIR")

    def test_unreachable(self):
        t = self.task(LA + "20天内到港，禁止空运")
        self.assertEqual(t["steps"][-1]["tool"], "clarify")
        self.assertNotIn("sheet", t)

    def test_moq_recovery(self):
        t = self.task(ONE.replace("500", "5"))
        self.assertEqual(t["status"], "clarify")
        self.assertTrue(t["suggestions"])

    def test_tier_does_not_apply(self):
        s = self.task(ONE + "是否可以加量")["sheet"]
        self.assertIn(1000, [x["quantity"] for x in s["suggestions"]])
        self.assertEqual(s["quantity"], 500)

    def test_tier_respects_budget(self):
        s = self.task(ONE + "加量，总预算 USD 12000")["sheet"]
        self.assertEqual(s["suggestions"], [])

    def save(self, **p):
        return preferences.handle(dict(client=1, revision=0, action="save", **p))

    def test_empty_default(self):
        self.assertEqual(preferences.handle(dict(client=1))["clauses"], [])

    def test_distinct_profiles(self):
        self.save(sku="DEMO-01", quantity="500")
        self.assertEqual(preferences.handle(dict(client=2))["profile"], {})

    def test_only_missing(self):
        self.save(
            sku="DEMO-01",
            quantity="500",
            lane="LAX",
            mode="air",
            cap="35",
            verified=True,
        )
        preview = preferences.handle(
            dict(
                client=1,
                message="DEMO-01 600 张，发往东京，只能海运，总预算 USD 20000，演示",
            )
        )
        self.assertFalse(preview["clauses"])

    def test_changed_sku_skips_price(self):
        self.save(sku="DEMO-01", cap="25", quantity="500")
        self.assertFalse(
            preferences.handle(dict(client=1, message="DEMO-02"))["clauses"]
        )

    def test_clear_profile(self):
        self.save(mode="sea")
        preferences.handle(dict(client=1, action="delete", revision=1))
        self.assertEqual(preferences.handle(dict(client=1))["revision"], 2)
        self.assertFalse(preferences.handle(dict(client=1))["profile"])

    def test_stale_profile(self):
        self.save(mode="sea")
        with self.assertRaises(ValueError):
            self.save(mode="air")

    def test_profile_whitelist(self):
        for p in [
            dict(mode="truck"),
            dict(quantity="-10"),
            dict(sku="DEMO-99"),
            dict(cap="0"),
            dict(verified="false"),
            dict(notes="test"),
            {},
        ]:
            with self.subTest(p=p), self.assertRaises(ValueError):
                self.save(**p)

    def test_profile_to_query(self):
        self.save(sku="DEMO-01", quantity="500", mode="sea", lane="LAX", cap="29")
        query = "，".join(preferences.handle(dict(client=1))["clauses"])
        task = self.task(query + "，毛利率25%")
        self.assertEqual(task["limits"]["unit_cap"], "29.00")
        self.assertEqual(task["sheet"]["shipping"]["mode"], "CIF")

    def test_white_margin(self):
        im = Image.new("RGB", (100, 120), "black")
        result, cropped = visual_encoder.subject(ImageOps.expand(im, 20, "white"))
        self.assertTrue(cropped)
        self.assertEqual(result.size, im.size)

    def test_flat_photo_unchanged(self):
        self.assertFalse(
            visual_encoder.subject(Image.new("RGB", (100, 100), "white"))[1]
        )

    def test_multi_reference(self):
        b = base64.b64encode(vision.photo("DEMO-01")).decode()
        with patch.object(visual_encoder, "available", return_value=False):
            r = vision.search(dict(content=b, content2=b, content3=b))
        self.assertEqual(r["references"], 3)
        self.assertEqual(r["matches"][0]["sku"], "DEMO-01")
        self.assertEqual(r["engine"], "OpenCV")

    def test_no_fake_semantic(self):
        with (
            patch.object(visual_encoder, "available", return_value=False),
            self.assertRaises(ValueError),
        ):
            vision.search(dict(query="北欧简约"))

    def test_explicit_encoder_requires_model(self):
        with (
            patch.object(visual_encoder, "available", return_value=False),
            self.assertRaises(ValueError),
        ):
            vision.search(dict(query="modern", method="clip"))

    def test_style_alias(self):
        self.assertIn("vintage", visual_encoder.description("复古几何"))

    def test_reject_corrupt_second_photo(self):
        b = base64.b64encode(vision.photo("DEMO-01")).decode()
        with self.assertRaises(ValueError):
            vision.search(dict(content=b, content2="!!!!"))

    def test_invalid_method(self):
        with self.assertRaises(ValueError):
            vision.search(dict(method="other"))

    def test_spec_takes_precedence(self):
        self.save(sku="DEMO-01", quantity="500", cap="25")
        self.assertFalse(
            preferences.handle(dict(client=1, message="gray 160 x 230 cm"))["clauses"]
        )

    def test_bad_quote_not_linked(self):
        t = sourcing.confirm(self.task(LA + "最快到港"))
        with (
            patch.dict(logistics.LANES["LAX"], air_days=99),
            self.assertRaises(ValueError),
        ):
            workflow.link(dict(task=t["id"], client=1))

    def test_locked_moq(self):
        t = self.task(ONE.replace("500", "5") + "数量固定")
        self.assertEqual(t["status"], "clarify")
        self.assertFalse(t["suggestions"])
