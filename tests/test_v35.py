"""Acceptance tests for negotiation, decision quality, and the simulated ledger."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from decimal import Decimal as D
import storage, sourcing, vision
from PIL import Image
import base64
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from itertools import product
import crm, insights, workflow, negotiation, limits
import business

ONE = "DEMO-01 500 张，20 天内生产，毛利率 25%，"
TWO = "DEMO-01 500 张，DEMO-02 150 张，20 天内生产，"


class Cases(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        switch = patch.object(storage, "DB", Path(tmp.name) / "demo.db")
        switch.start()
        self.addCleanup(switch.stop)
        storage.init()

    def task(self, msg, **kw):
        return sourcing.start(dict(message=msg, **kw))

    def block(self, msg):
        t = self.task(msg)
        self.assertEqual(t["status"], "clarify")
        with self.assertRaises(ValueError):
            sourcing.confirm(t)

    def test_colloquial(self):
        self.block(ONE + "CIF Los Angeles，每张别超过25美元")

    def test_strict(self):
        self.block(ONE + "单价低于22.94美元")

    def test_english(self):
        self.block(ONE + "keep each rug under $22.94")

    def test_supplier(self):
        for text in [
            "不要松原地毯",
            "松原地毯除外",
            "别选松原地毯",
            "不选松原地毯",
            "不要由松原地毯供货",
        ]:
            self.assertEqual(
                self.task(ONE + text)["sheet"]["lines"][0]["chosen"]["id"], "A"
            )

    def test_negation(self):
        for text in [
            "不需要同厂",
            "不用同一家工厂",
            "无需同厂",
            "different suppliers allowed",
        ]:
            self.assertEqual(
                self.task(TWO + text + "，最低成本")["sheet"]["total_price"], 16870
            )

    def test_budgeted_speed(self):
        s = self.task(ONE + "最高单价 USD 24，生产最快")["sheet"]
        self.assertEqual(s["lines"][0]["chosen"]["days"], 15)
        self.assertEqual(s["total_price"], 11760)

    def test_no_blank_search(self):
        for color in ["white", "black"]:
            probe = Image.new("RGB", (150, 200), color)
            r = vision.search(
                dict(content=base64.b64encode(vision.jpeg(probe)).decode())
            )
            self.assertEqual(r["matches"], [])

    def revise(self, t, text):
        return self.task(text, parent=t["id"], amend=True)

    def link(self, task=None):
        key = (task or self.task(TWO + "最低成本"))["id"]
        sourcing.confirm(dict(id=key))
        record = dict(client=1, task=key)
        workflow.link(record)
        return record

    def test_bound(self):
        self.assertEqual(self.task(ONE + "最高单价 USD 22.94")["status"], "ready")

    def test_total_strict(self):
        self.block(ONE + "整单低于 USD 11470")

    def test_ambiguous(self):
        self.block(ONE + "必须满足客户特殊要求")

    def test_common_conflict(self):
        self.block(TWO + "必须同厂，无需同厂")

    def test_max_one(self):
        self.assertEqual(self.task(TWO + "最多一家工厂")["sheet"]["total_cost"], 12870)

    def test_max_two(self):
        self.assertEqual(
            self.task(TWO + "最多两家供应商")["sheet"]["total_cost"], 12650
        )

    def test_bad_count(self):
        for n in (0, 9):
            self.block(TWO + f"最多{n}家供应商")

    def test_all_strategies(self):
        s = self.task(ONE + "均衡优先")["sheet"]
        self.assertEqual(s["priority"], "balanced")
        self.assertEqual(
            [r["priority"] for r in s["alternatives"]], ["cost", "fastest", "balanced"]
        )
        self.assertEqual(s["lines"][0]["chosen"]["id"], "A")

    def test_exhaustive(self):
        for n in (150, 500, 1100):
            for k in (1, 2):
                for limit in (50000, 90000):
                    task = self.task(
                        f"DEMO-01 500 张，DEMO-02 {n} 张，DEMO-03 500 张，最多{k}家工厂，总预算 USD {limit}，最快生产"
                    )
                    products = {p["sku"]: p for p in storage.catalog()}
                    quantities = (500, n, 500)
                    combos = product(
                        *[
                            [
                                o
                                for o in business.compare_suppliers(
                                    products[sku], qty, None
                                )
                                if o["eligible"]
                            ]
                            for sku, qty in zip(
                                ("DEMO-01", "DEMO-02", "DEMO-03"), quantities
                            )
                        ]
                    )
                    feasible = []
                    for picks in combos:
                        if len({p["id"] for p in picks}) > k:
                            continue
                        price = sum(
                            (p["cost"] / D(".75")).quantize(
                                D(".01"), rounding="ROUND_CEILING"
                            )
                            * q
                            for p, q in zip(picks, quantities)
                        )
                        if price <= limit:
                            feasible.append(
                                (
                                    max(p["days"] for p in picks),
                                    sum(p["total"] for p in picks),
                                )
                            )
                    if not feasible:
                        self.assertEqual(task["status"], "clarify")
                        self.assertNotIn("sheet", task)
                        continue
                    sheet = task["sheet"]
                    self.assertEqual(
                        (
                            max(l["chosen"]["days"] for l in sheet["lines"]),
                            sheet["total_cost"],
                        ),
                        min(feasible),
                    )

    def test_keeps_limits(self):
        t = self.task(ONE + "排除松原地毯，最高单价 USD 27")
        n = self.revise(t, "数量改成 1000 张，其他条件不变")
        self.assertEqual(n["limits"], t["limits"])
        self.assertEqual(n["sheet"]["quantity"], 1000)

    def test_multi_update(self):
        v = self.revise(self.task(TWO + "同厂"), "DEMO-02 改为 800 张")
        self.assertEqual([l["quantity"] for l in v["sheet"]["lines"]], [500, 800])

    def test_reverse_follow_up(self):
        a = self.task(
            "Please quote 500 units of DEMO-01 and 300 units of DEMO-02 at 25% margin."
        )
        n = self.revise(a, "DEMO-01 改为 650 张")
        self.assertEqual([l["quantity"] for l in n["sheet"]["lines"]], [650, 300])

    def test_server_review(self):
        bad = dict(
            choice="cost",
            sku="DEMO-01",
            quantity="500",
            unit_cap="",
            total_cap="",
            supplier="",
            excluded="",
            mode="air",
        )
        with (
            patch("sourcing.model_available", return_value=True),
            patch("agent.choose", return_value=(bad, {})),
        ):
            a = self.task(ONE + "最低成本", use_model=True)
        with self.assertRaises(ValueError):
            sourcing.confirm(dict(id=a["id"]))
        self.assertTrue(sourcing.confirm(dict(id=a["id"], reviewed=True))["confirmed"])

    def test_ambiguous_update(self):
        with self.assertRaises(ValueError):
            self.revise(self.task(TWO), "改为 600 张")

    def test_unknown_sku(self):
        with self.assertRaises(ValueError):
            self.revise(self.task(ONE), "DEMO-03 改为 500 张")

    def test_threshold_update(self):
        n = self.revise(
            self.task(ONE + "最高单价 USD 20"), "单价上限改为 24 美元，交期优先"
        )
        self.assertEqual(n["sheet"]["total_price"], 11760)

    def test_followup_conditions(self):
        a = self.task("DEMO-01 500 张，CIF Los Angeles")
        b = self.revise(a, "每张别超 25 美元，只能海运，不要松原地毯")
        c = self.revise(b, "数量改成 1000 张，其他条件不变")
        self.assertEqual(c["limits"]["transport"], "sea")
        self.assertEqual(c["limits"]["unit_cap"], "25.00")
        self.assertEqual(c["limits"]["exclude"], ["松原地毯"])
        self.assertEqual(c["request"]["items"][0]["quantity"], 1000)

    def test_add_missing_qty(self):
        n = self.revise(self.task("DEMO-01，20 天内生产"), "500 张")
        self.assertEqual(n["status"], "ready")

    def test_simulation(self):
        a = self.task(ONE + "最低成本")
        r = sourcing.simulate(
            dict(parent=a["id"], message="毛利率改为20%，生产改为15天，成本优先")
        )
        self.assertEqual(r["total"], 11025)
        self.assertEqual(len(sourcing.history()), 1)

    def test_reject_wrong_types(self):
        for bad in [
            dict(message="x", source="unknown"),
            dict(message=ONE, parent=True),
            dict(message=ONE, use_model="yes"),
            dict(message=ONE, margin=0),
        ]:
            with self.assertRaises(ValueError):
                negotiation.parse(bad)

    def test_model_evidence(self):
        text = ONE + "最高单价 USD 24"
        schema = negotiation.schema(text)
        self.assertEqual(schema["properties"]["unit_cap"]["enum"], ["", "24"])
        reading = dict(
            choice="fastest",
            sku="DEMO-01",
            quantity="500",
            unit_cap="99",
            total_cap="",
            excluded="",
            supplier="Fake",
            mode="unknown",
        )
        _, ok, missing = negotiation.audit(
            reading, sourcing.requirements(dict(message=text)), text
        )
        self.assertEqual(ok, dict(sku="DEMO-01", quantity="500"))
        self.assertEqual(missing, ["unit_cap", "supplier"])

    def test_bad_model_fallback(self):
        with (
            patch("sourcing.model_available", return_value=True),
            patch("agent.choose", return_value=({"bad": True}, {})),
        ):
            t = self.task(ONE + "成本优先", use_model=True)
        self.assertTrue(t["steps"][1]["fallback"])
        self.assertEqual(t["sheet"]["total_cost"], 8600)

    def test_strict_cap_rechecked(self):
        s = self.task(ONE + "最高单价 USD 22.94")["sheet"]
        s["conditions"]["limits"]["unit_cap_strict"] = True
        with self.assertRaises(ValueError):
            limits.check(s)

    def test_no_stale_confirm(self):
        a = self.task(ONE)
        self.revise(a, "改为 600 张")
        with self.assertRaises(ValueError):
            sourcing.confirm(a)

    def test_no_stale_edit(self):
        a = self.task(ONE)
        self.revise(a, "改为 600 张")
        with self.assertRaises(ValueError):
            self.revise(a, "改为 800 张")

    def test_reopen_after_restart(self):
        a = self.task(ONE)
        self.revise(a, "改为 600 张")
        storage.init()
        with storage.connect() as db:
            self.assertEqual(len(workflow.family(db, a["id"])["versions"]), 2)

    def test_draft_link_blocked(self):
        a = self.task(TWO)
        with self.assertRaises(ValueError):
            workflow.link(dict(task=a["id"], client=1))

    def test_refuse_wrong_owner(self):
        ref = self.link()
        with self.assertRaises(ValueError):
            workflow.win(dict(ref, client=2))

    def test_already_linked(self):
        with self.assertRaises(ValueError):
            workflow.link(self.link())

    def test_double_win(self):
        ref = self.link()
        workflow.win(ref)
        with self.assertRaises(ValueError):
            workflow.win(ref)

    def test_concurrent_win(self):
        ref = self.link()

        def try_win(i):
            try:
                workflow.win(ref)
            except ValueError:
                return False
            return True

        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sum(pool.map(try_win, range(2))), 1)

    def test_expired_win(self):
        ref = self.link()
        with storage.connect() as db:
            db.execute(
                "UPDATE tasks SET data=json_set(data,'$.sheet.expiry','2020-01-01')"
            )
        with self.assertRaises(ValueError):
            workflow.win(ref)

    def test_superseded_win(self):
        a = self.task(TWO)
        ref = self.link(a)
        b = self.revise(a, "DEMO-02 改为 600 张")
        sourcing.confirm(b)
        with self.assertRaises(ValueError):
            workflow.win(ref)
        self.assertEqual(crm.directory()["batches"][0]["id"], b["id"])

    def test_unconfirmed_revision(self):
        a = self.task(TWO)
        self.link(a)
        self.revise(a, "DEMO-02 改为 600 张")
        self.assertEqual(crm.directory()["batches"][0]["id"], a["id"])

    def test_locked_win(self):
        a = self.task(TWO)
        workflow.win(self.link(a))
        with self.assertRaises(ValueError):
            self.revise(a, "DEMO-02 改为 600 张")

    def test_draft_follows_version(self):
        ref = self.link()
        self.assertIn(f"VT-{ref['task']:05d}", crm.details({"id": 1})["draft"])

    def test_balanced_ledger(self):
        def totals():
            with storage.connect() as db:
                return insights.portfolio(
                    db, "2000-01-01", date.today().isoformat(), None
                )

        before = totals()
        workflow.win(self.link())
        after = totals()
        for key, change in [
            ("orders", 1),
            ("revenue", 1687000),
            ("cost", 1265000),
            ("qty", 650),
        ]:
            self.assertEqual(after["summary"][key] - before["summary"][key], change)
        for key in ("revenue", "qty", "cost"):
            self.assertEqual(
                sum(p[key] for p in after["products"]), after["summary"][key]
            )
        self.assertFalse(any(p["label"].startswith("VT-") for p in after["products"]))
