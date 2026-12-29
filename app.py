"""Local interview demo. Start with python app.py --open."""

import argparse
import json
import re
import webbrowser
from contextlib import nullcontext
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import crm
import documents
from document_readers import inquiry
import insights
import logistics
import selling
import sourcing
import vision
import workflow
import preferences
import storage
from business import SUPPLIERS
from copilot import ROOT, analyze, model_available
from knowledge import Knowledge
from local_model import local_server
from quotation import pdf

UPLOADS = {
    "/api/vision/search": vision.search,
    "/api/vision/bind": vision.bind,
    "/api/vision/ocr": vision.screenshot,
    "/api/documents/preview": documents.preview,
    "/api/documents/commit": documents.commit,
}
SALES_ROUTES = {
    "/api/preferences": preferences.handle,
    "/api/tasks/link": workflow.link,
    "/api/tasks/win": workflow.win,
    "/api/tasks/simulate": sourcing.simulate,
    "/api/tasks/confirm": sourcing.confirm,
    "/api/offers/review": documents.review_offer,
    **UPLOADS,
    "/api/documents/compare": documents.compare,
    "/api/documents/inquiry": inquiry,
    "/api/freight": logistics.estimate,
    "/api/freight/quotes": logistics.save,
    "/api/customers": crm.profile,
    "/api/customer": crm.details,
    "/api/link": crm.link,
    "/api/win": crm.close_sale,
    "/api/analytics": insights.report,
    "/api/negotiate": selling.negotiate,
    "/api/offer": selling.save_offer,
    "/api/listing": selling.listing,
}


class Handler(BaseHTTPRequestHandler):
    def reply(self, payload, code=200, mime=None):
        data = payload if mime else storage.encode(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", mime or "application/json; charset=utf-8")
        if mime == "application/pdf":
            self.send_header(
                "Content-Disposition",
                'attachment; filename="VERALOOM-' + self.path.split("/")[-1] + '"',
            )
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.headers.get("Host") not in [
            f"{n}:{self.server.server_port}" for n in ("localhost", "127.0.0.1")
        ]:
            return self.reply({}, 403)
        assets = {
            "/": ("index.html", "text/html"),
            "/app.js": ("app.js", "text/javascript"),
            "/style.css": ("style.css", "text/css"),
            "/sales.css": ("sales.css", "text/css"),
            "/sales.js": ("sales.js", "text/javascript"),
            "/freight.js": ("freight.js", "text/javascript"),
            "/documents.js": ("documents.js", "text/javascript"),
            "/documents.css": ("documents.css", "text/css"),
            "/tasks.js": ("tasks.js", "text/javascript"),
            "/tasks.css": ("tasks.css", "text/css"),
            "/api/benchmark": ("data/benchmark36.json", "application/json"),
            "/api/benchmark/v35": ("data/benchmark35.json", "application/json"),
            "/planning.js": ("planning.js", "text/javascript"),
            "/planning.css": ("planning.css", "text/css"),
            "/api/benchmark/v34": ("data/benchmark34.json", "application/json"),
            "/workflow.js": ("workflow.js", "text/javascript"),
            "/workflow.css": ("workflow.css", "text/css"),
            "/api/benchmark/v33": ("data/benchmark.json", "application/json"),
            "/vision.css": ("vision.css", "text/css"),
            "/vision.js": ("vision.js", "text/javascript"),
        }
        photo = re.fullmatch(r"/api/photos/([A-Z]{1,12}-[0-9]{1,9})", self.path)
        if photo:
            try:
                return self.reply(vision.photo(photo[1]), mime="image/jpeg")
            except ValueError:
                return self.reply({}, 404)
        if self.path == "/api/offers":
            return self.reply(documents.registry())
        if self.path == "/api/tasks":
            return self.reply(sourcing.history())
        task = re.fullmatch(r"/api/tasks/([1-9][0-9]{0,8})(\.pdf)?", self.path)
        if task:
            try:
                with storage.connect() as db:
                    result = sourcing.get(db, task[1])
                    if (
                        result["confirmed"]
                        and not task[2]
                        and not result["flow"]["won"]
                    ):
                        result["risks"] = workflow.risks(db, result["sheet"])
            except ValueError:
                return self.reply({}, 404)
            if not task[2]:
                return self.reply(result)
            if not result["confirmed"]:
                return self.reply({"error": "请先确认报价。"}, 409)
            return self.reply(
                pdf(dict(result["sheet"], id=result["id"])), mime="application/pdf"
            )
        if self.path in ("/catalog-template.xlsx", "/supplier-example.pdf"):
            return self.reply(
                (ROOT / "data" / self.path[1:]).read_bytes(),
                mime="application/octet-stream",
            )
        if self.path == "/api/documents":
            return self.reply(documents.history())
        if self.path in assets:
            name, mime = assets[self.path]
            return self.reply((ROOT / name).read_bytes(), mime=mime + "; charset=utf-8")
        if self.path == "/health":
            return self.reply(
                {
                    "app": "CrossBorder Copilot",
                    "version": "3.6.0",
                    "model": model_available(),
                    "local": self.server.local_model,
                    "search": self.server.kb.engine,
                }
            )
        if self.path == "/api/init":
            return self.reply(
                dict(
                    products=storage.catalog(),
                    suppliers=SUPPLIERS,
                    threads=storage.sessions(),
                    docs=self.server.kb.docs,
                    quotes=storage.quotes(),
                    crm=crm.directory(),
                    lanes=logistics.LANES,
                    fx=logistics.FX,
                )
            )
        if re.fullmatch("/api/threads/[a-f0-9]{32}", self.path):
            return self.reply(storage.history(self.path.split("/")[-1]))
        match = re.fullmatch(r"/api/quotes/([1-9][0-9]{0,12})[.]pdf", self.path)
        if match:
            rows = storage.quotes(int(match[1]))
            if rows:
                return self.reply(pdf(rows[0]), mime="application/pdf")
        self.reply({}, 404)

    def do_POST(self):
        if self.path not in SALES_ROUTES and self.path not in (
            "/api/tasks",
            "/chat",
            "/api/chat",
            "/api/preview",
            "/api/quotes",
            "/api/product",
            "/api/search",
        ):
            return self.reply({}, 404)
        hosts = [
            f"{name}:{self.server.server_port}" for name in ("127.0.0.1", "localhost")
        ]
        if self.headers.get("Host") not in hosts or self.headers.get("Origin") not in [
            None
        ] + ["http://" + h for h in hosts]:
            return self.reply({"error": "仅允许本地请求。"}, 403)
        if self.headers.get_content_type() != "application/json":
            return self.reply({"error": "请提交 JSON。"}, 415)
        try:
            size = int(self.headers.get("Content-Length", 0))
            limit = 4 * 1024**2 + 8192 if self.path in UPLOADS else 20000
            if self.path == "/api/vision/search":
                limit = 12 * 1024**2 + 8192
            if not 0 < size <= limit:
                raise ValueError("请求长度无效。")
            body = json.loads(self.rfile.read(size))
            if not isinstance(body, dict):
                raise ValueError("需要 JSON 对象。")
            if any(
                not isinstance(v, (str, bool, int, float, type(None)))
                for v in body.values()
            ):
                raise ValueError("字段格式不正确。")
            if self.path == "/api/tasks":
                return self.stream_task(body)
            if self.path in SALES_ROUTES:
                answer = SALES_ROUTES[self.path](body)
            elif self.path == "/api/chat":
                answer = storage.chat(body, self.server.kb)
            elif self.path == "/api/search":
                answer = self.server.kb.search(str(body.get("query", ""))[:500])
            elif self.path == "/api/product":
                answer = storage.update(body)
            elif self.path in ("/api/preview", "/api/quotes"):
                answer = storage.price(body, self.path == "/api/quotes")
            else:
                answer = analyze(
                    body.get("message"),
                    body.get("quantity"),
                    body.get("margin_pct", 25),
                    body.get("use_model") is True,
                )
        except (TypeError, KeyError, OverflowError):
            return self.reply({"error": "请核对请求字段。"}, 400)
        except ValueError as exc:
            return self.reply({"error": str(exc)}, 400)
        self.reply(answer)

    def stream_task(self, body):
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Connection", "close")
        self.end_headers()

        def emit(event):
            self.wfile.write((storage.encode(event) + "\n").encode())
            self.wfile.flush()

        try:
            result = sourcing.start(body, emit)
            emit(dict(result=result))
        except ConnectionError:
            return
        except ValueError as exc:
            emit(dict(error=str(exc)))
        except Exception as exc:
            self.log_error("Task failed (%s)", type(exc).__name__)
            emit(dict(error="任务执行失败，请检查输入或服务日志。"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--open", action="store_true")
    parser.add_argument(
        "--local", action="store_true", help="Start the installed local Qwen model"
    )
    parser.add_argument(
        "--test-db",
        action="store_true",
        help="Use a separate database for integration checks",
    )
    args = parser.parse_args()
    if args.test_db:
        storage.DB = storage.DB.with_name("integration.sqlite3")
    storage.init()
    with (
        local_server() if args.local else nullcontext(),
        ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server,
    ):
        server.local_model = args.local
        server.kb = Knowledge(imports=documents.passages)
        url = f"http://127.0.0.1:{server.server_port}/"
        print("CrossBorder Copilot  " + url + "   |   Ctrl+C to stop", flush=True)
        if args.open:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
