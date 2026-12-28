import io
import json
import os
import unittest
from decimal import Decimal
from unittest.mock import patch

from copilot import ROOT, analyze

REQUEST = "Hi, we are looking for 80 beige polyester rugs, 160 × 230 cm. Can you confirm MOQ and price?"


class DemoTests(unittest.TestCase):
    def test_fixture(self):
        cases = json.loads((ROOT/"tests/fixtures/quote_cases.json").read_text(), parse_float=Decimal)
        for c in cases:
            args = c["input"]
            r = analyze(args["sku"], args["quantity"], args["target_margin"]*100)
            self.assertEqual(r["quote"], c["expected"])

    def test_small_order(self):
        r = analyze(REQUEST)
        self.assertEqual(r["matches"], ["DEMO-01"])
        self.assertEqual(r["gap"],20)
        self.assertIn("surcharge",r["supplier"])
        self.assertIsNone(r["quote"])
        self.assertNotIn("calculate_quote",[t["tool"] for t in r["trace"]])

    def test_confirmed_quantity(self):
        r = analyze(REQUEST,100)
        self.assertEqual(r["original_quantity"],80)
        self.assertEqual(r["quote"]["total_price"],2400)
        self.assertIn("USD 24.00",r["buyer"])

    def test_boundary(self):
        for n,expected in ((99,"below_moq"),(100,"quoted"),(101,"quoted")):
            self.assertEqual(analyze("DEMO-01",n)["status"],expected)

    def test_missing_quantity(self):
        r = analyze("I'm interested in beige wool rugs, 160 × 230 cm. What is the MOQ?")
        self.assertEqual(r["status"],"need_quantity")
        self.assertIn("50 units",r["buyer"])
        self.assertIn("How many",r["buyer"])

    def test_unknown_cost(self):
        r = analyze("Please quote 60 units of DEMO-05.")
        self.assertEqual(r["status"],"need_cost")
        self.assertIsNone(r["quote"])

    def test_invalid_quantity(self):
        for n in (0,-1,1.2,True,"abc"):
            with self.assertRaises(ValueError):
                analyze("DEMO-01",n)

    def test_invalid_margin(self):
        for m in (100,-1,"NaN","Infinity", "5.555"):
            with self.assertRaises(ValueError):
                analyze("DEMO-01",100,m)

    def test_round_up(self):
        q = analyze("DEMO-01",100,30)["quote"]
        self.assertEqual(q["unit_price"],Decimal("25.72"))
        self.assertEqual(q["total_price"],2572)

    def test_chinese(self):
        r = analyze("想采购150张灰色涤纶地毯，尺寸160×230cm。")
        self.assertEqual(r["product"]["sku"],"DEMO-04")
        self.assertEqual(r["quote"]["unit_price"],Decimal("24.67"))

    def test_wrong_size_or_sku(self):
        for text in ("DEMO-99","DEMO-02 160x230 cm","80 beige polyester rugs 180x250 cm"):
            self.assertEqual(analyze(text)["status"],"no_match")

    def test_multiple_options(self):
        self.assertEqual(analyze("80 beige polyester rugs")["status"],"clarify")

    def test_conflicting_quantities(self):
        with self.assertRaises(ValueError):
            analyze("DEMO-01 100张或200张")

    def test_no_cost_or_margin_in_draft(self):
        reply = analyze("DEMO-01",200,40)["buyer"]
        for term in ("18.00","margin","cost","profit","40%","3,600"):
            self.assertNotIn(term,reply)
        self.assertIn("subject to confirmation",reply)

    @patch.dict(os.environ,COPILOT_MODEL="mock",COPILOT_API_KEY="mock")
    @patch("urllib.request.urlopen")
    def test_mock_model_tool(self,send):
        def response(args):
            call = {"function":{"name":"search_skus","arguments":json.dumps(args)}}
            return io.BytesIO(json.dumps({"choices":[{"message":{"tool_calls":[call]}}]}).encode())
        send.return_value = response({"sku":"DEMO-01","quantity":100})
        r = analyze("100 units of DEMO-01",use_model=True)
        self.assertEqual(r["quote"]["total_price"],2400)
        self.assertNotIn(b"unit_cost",send.call_args.args[0].data)
        send.return_value = response({"sku":"DEMO-01","unit_cost":1})
        with self.assertRaises(ValueError):
            analyze("100 units of DEMO-01",use_model=True)
        send.return_value = response({"sku":"DEMO-01","quantity":101})
        with self.assertRaises(ValueError):
            analyze("100 units of DEMO-01",use_model=True)

    @patch.dict(os.environ,COPILOT_MODEL="mock",COPILOT_API_KEY="mock")
    @patch("urllib.request.urlopen")
    def test_reject_fabricated_dimensions(self,send):
        fields = {"color":"beige","material":"wool","width_cm":160,"length_cm":230}
        fn = {"name":"search_skus","arguments":json.dumps(fields)}
        payload = {"choices":[{"message":{"tool_calls":[{"function":fn}]}}]}
        send.return_value = io.BytesIO(json.dumps(payload).encode())
        with self.assertRaises(ValueError):
            analyze("I need 100 beige wool rugs.",use_model=True)

    @patch.dict(os.environ,COPILOT_MODEL="mock",COPILOT_API_KEY="mock")
    @patch("urllib.request.urlopen")
    def test_sku_only_excludes_unrequested_attributes(self,send):
        fn = {"name":"search_skus","arguments":json.dumps({"sku":"DEMO-05","material":"wool"})}
        payload = {"choices":[{"message":{"tool_calls":[{"function":fn}]}}]}
        send.return_value = io.BytesIO(json.dumps(payload).encode())
        with self.assertRaises(ValueError):
            analyze("60 units of DEMO-05",use_model=True)
        schema = json.loads(send.call_args.args[0].data)["tools"][0]["function"]["parameters"]
        self.assertEqual(set(schema["properties"]),{"sku","quantity"})
