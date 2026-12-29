"""V3.2 document import and retrieval against isolated workspaces."""

import base64
import io
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from pypdf import PdfWriter
from reportlab.pdfgen.canvas import Canvas

import documents
import storage
from copilot import ROOT
from document_readers import excel, inquiry, quote_rows
from knowledge import Knowledge


def upload(kind="offers", content=None):
    name = "catalog-template.xlsx" if kind == "products" else "supplier-example.pdf"
    if content is None:
        content = (ROOT / "data" / name).read_bytes()
    return dict(kind=kind, name=name, content=base64.b64encode(content).decode())


def confirmed(body, selected="0"):
    review = documents.preview(body)
    return dict(body, selected=selected, expected=review["expected"])


def make_pdf(text):
    out = io.BytesIO()
    canvas = Canvas(out)
    canvas.drawString(35, 750, text)
    canvas.showPage()
    canvas.save()
    return out.getvalue()


class DocumentTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        switch = patch.object(storage, "DB", Path(tmp.name) / "v32.sqlite3")
        switch.start()
        self.addCleanup(switch.stop)
        storage.init()
        self.kb = Knowledge(vectors=False, imports=documents.passages)

    def test_selective_excel_import_and_live_catalog(self):
        body = upload("products")
        preview = documents.preview(body)
        self.assertEqual(len(preview["rows"]), 3)
        self.assertEqual(
            sum(Decimal(r["unit_cost"]) for r in preview["rows"]), Decimal("66.50")
        )
        self.assertEqual(len(storage.catalog()), 30)
        self.assertEqual(documents.history()["batches"], [])
        self.assertEqual(documents.commit(confirmed(body, "0,2"))["count"], 2)
        storage.init()
        self.assertEqual(len(storage.catalog()), 32)
        self.assertEqual(documents.history()["batches"][0]["count"], 2)
        result = storage.chat(dict(message="DEMO-31 500 张报价"), self.kb)
        self.assertEqual(result["product"]["unit_cost"], "15.50")
        self.assertIn("第 6 行", self.kb.search("DEMO-31")[0]["source"])
        self.assertFalse(self.kb.search("DEMO-310"))
        rows = documents.preview(body)["rows"]
        self.assertEqual([bool(r["errors"]) for r in rows], [True, False, True])

    def test_sheet_errors_and_duplicates(self):
        blob = base64.b64decode(upload("products")["content"])
        header = ["货号", "颜色", "材质", "宽cm", "长cm", "MOQ", "成本USD"]
        item = ["ABC-20", "米色", "涤纶", 150, 200, 80, 12.99]

        def cells(values):
            return [SimpleNamespace(value=v, data_type="s") for v in values]

        with patch("document_readers.load_workbook") as load:
            sheet = SimpleNamespace(
                sheet_state="visible", title="Demo", max_row=5, max_column=7
            )
            load.return_value.worksheets = [sheet]
            grid = [
                header,
                item,
                item,
                ["AB-9", *item[1:-1], None],
                ["ABC-02", *item[1:-1], -1],
            ]
            sheet.iter_rows = lambda **kw: map(cells, grid)
            rows = excel(blob)
            self.assertTrue(all(r["errors"] for r in rows))
            self.assertEqual(rows[0]["color"], "beige")
            self.assertIn("缺少", rows[2]["errors"][0])
            sheet.iter_rows = lambda **kw: [[SimpleNamespace(data_type="f")]]
            with self.assertRaisesRegex(ValueError, "公式"):
                excel(blob)

    def test_stale_and_invalid_selections_are_atomic(self):
        body = upload("products")
        first = confirmed(body)
        second = confirmed(body, "0,1")
        documents.commit(first)
        for bad in [
            second,
            confirmed(body, "0,1"),
            confirmed(body, "1,500"),
            confirmed(body, "-1"),
        ]:
            with self.assertRaises(ValueError):
                documents.commit(bad)
        self.assertEqual(len(storage.catalog()), 31)
        self.assertEqual(len(documents.records()), 1)

    def test_multiple_offers_filters_and_no_catalog_changes(self):
        original = storage.catalog()
        body = upload()
        rows = documents.preview(body)["rows"]
        self.assertEqual([r["days"] for r in rows], [18, 24, 12])
        self.assertFalse(rows[0]["warning"])
        self.assertIn("-48.9%", rows[2]["warning"])
        documents.commit(confirmed(body, "0,1,2"))
        args = dict(sku="DEMO-01", quantity=500, days=20)
        result = documents.compare(args)
        self.assertEqual(result[0]["total"], 8800)
        self.assertEqual(result[1]["reasons"], ["还差 100 张"])
        self.assertEqual(result[2]["reasons"], ["超期 4 天"])
        self.assertEqual(documents.compare(dict(args, days=25))[0]["total"], 8400)
        self.assertTrue(
            all(r["reasons"] for r in documents.compare(dict(args, quantity=50)))
        )
        self.assertEqual(storage.catalog(), original)
        self.assertTrue(all(r["errors"] for r in documents.preview(body)["rows"]))
        self.assertEqual(documents.compare(dict(args, sku="DEMO-02")), [])

    def test_changed_baseline_requires_repreview(self):
        body = confirmed(upload())
        storage.update(dict(sku="DEMO-01", moq=100, unit_cost="12.00"))
        with self.assertRaisesRegex(ValueError, "重新预览"):
            documents.commit(body)
        self.assertEqual(documents.records(), [])

    def test_text_pdf_citations_and_no_model_evidence_selection(self):
        body = upload("notes", make_pdf("Hawthorn wrapping policy: pack flat."))
        self.assertFalse(documents.passages())
        documents.commit(confirmed(body))
        with (
            patch("agent.model_available", return_value=True),
            patch("agent.answer_from_docs") as choose,
        ):
            r = storage.chat(
                dict(message="查文档 Hawthorn", action="knowledge", use_model=True),
                self.kb,
            )
            choose.assert_not_called()
        self.assertIn("Hawthorn", r["note"])
        self.assertIn("第 1 页", r["sources"][0]["source"])
        self.assertTrue(r["sources"][0]["imported"])

    def test_unusable_pdf(self):
        writer = PdfWriter()
        writer.add_blank_page(width=200, height=200)
        stream = io.BytesIO()
        writer.write(stream)
        body = upload("offers", stream.getvalue())
        self.assertIn("OCR", documents.preview(body)["rows"][0]["errors"][0])
        with self.assertRaises(ValueError):
            documents.commit(confirmed(body))
        writer.encrypt("demo")
        stream = io.BytesIO()
        writer.write(stream)
        with self.assertRaisesRegex(ValueError, "加密"):
            documents.preview(upload("notes", stream.getvalue()))

    def test_bad_uploads(self):
        for bad in [
            dict(upload(), name="../a.pdf"),
            dict(upload(), content="%"),
            upload("products", b"broken"),
            upload("notes", b"x" * (3 * 1024**2 + 1)),
            dict(upload(), kind="other"),
            dict(upload(), name="x.xlsm"),
        ]:
            with self.assertRaises(ValueError):
                documents.preview(bad)

    def test_pdf_table_and_unit_checks(self):
        rows = list(
            quote_rows(
                "Supplier: Mill\nSKU Unit Price (USD) MOQ Lead time (days)\nABC-01 20.50 200 14\nDEF-02 19 500 10"
            )
        )
        self.assertEqual([r["unit_cost"] for r in rows], ["20.50", "19.00"])
        self.assertNotIn("DEF-02", rows[0]["excerpt"])
        base = "供应商：演示工厂\nSKU: ABC-01\n单价：USD 12.34/张\n起订量：200 张\n交期：12天"
        self.assertFalse(next(quote_rows(base))["errors"])
        for bad in [
            base.replace("USD", "CNY"),
            base.replace("/张", "/m2"),
            base.replace("12天", "2 weeks"),
            base.replace("200", "0"),
        ]:
            self.assertTrue(next(quote_rows(bad))["errors"])

    def test_separately_positioned_table_cells(self):
        out = io.BytesIO()
        canvas = Canvas(out)
        canvas.drawString(42, 780, "Supplier: Example")
        for x, label, value in zip(
            [42, 130, 305, 400],
            ["SKU", "Unit Price (USD)", "MOQ", "Lead time (days)"],
            ["ABC-10", "17.77", "80", "16"],
        ):
            canvas.drawString(x, 750, label)
            canvas.drawString(x, 720, value)
        canvas.save()
        result = documents.preview(upload("offers", out.getvalue()))["rows"][0]
        self.assertFalse(result["errors"])
        self.assertEqual(result["unit_cost"], "17.77")
        self.assertIn("无目录基准价", result["warning"])

    def test_inquiry_contract(self):
        res = inquiry(
            dict(
                text="80 beige polyester rugs, 160 x 230 cm. Please confirm MOQ, unit price and lead time. buyer@example.com"
            )
        )
        self.assertEqual(res["fields"]["quantity"], 80)
        self.assertEqual(res["fields"]["size"]["length_cm"], 230)
        self.assertEqual(res["requested"], ["MOQ", "单价", "交期"])
        self.assertEqual(res["missing"], [])
        self.assertEqual(res["email"], "buyer@example.com")
        self.assertIn(
            "采购数量", inquiry(dict(text="DEMO-01, MOQ 100 pcs?"))["missing"]
        )
        with self.assertRaises(ValueError):
            inquiry(dict(text="80 beige rugs and 90 grey rugs"))
