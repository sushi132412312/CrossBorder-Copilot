"""Local interview demo. Start with python app.py --open."""
import argparse
from contextlib import nullcontext
from local_model import local_server
import json
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from copilot import ROOT, analyze, model_available


class Handler(BaseHTTPRequestHandler):
    def reply(self, payload, code=200):
        html = isinstance(payload,bytes)
        data = payload if html else json.dumps(payload,ensure_ascii=False,default=str).encode()
        self.send_response(code)
        self.send_header("Content-Type", ("text/html" if html else "application/json")+"; charset=utf-8")
        self.send_header("Content-Length",str(len(data)))
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Frame-Options","DENY")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path=="/":
            return self.reply((ROOT/"index.html").read_bytes())
        if self.path=="/health":
            return self.reply({"app":"CrossBorder Copilot","model":model_available(),"local":self.server.local_model})
        self.reply({},404)

    def do_POST(self):
        if self.path!="/chat":
            return self.reply({},404)
        hosts = [f"{name}:{self.server.server_port}" for name in ("127.0.0.1","localhost")]
        if self.headers.get("Host") not in hosts or self.headers.get("Origin") not in [None]+["http://"+h for h in hosts]:
            return self.reply({"error":"仅允许本地请求。"},403)
        if self.headers.get_content_type()!="application/json":
            return self.reply({"error":"请提交 JSON。"},415)
        try:
            size = int(self.headers.get("Content-Length",0))
            if not 0 < size <= 20000:
                raise ValueError("请求长度无效。")
            body = json.loads(self.rfile.read(size))
            if not isinstance(body,dict):
                raise ValueError("需要 JSON 对象。")
            answer = analyze(body.get("message"),body.get("quantity"),body.get("margin_pct",25),
                             body.get("use_model") is True)
        except ValueError as exc:
            return self.reply({"error":str(exc)},400)
        self.reply(answer)


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port",type=int,default=8765)
    parser.add_argument("--open",action="store_true")
    parser.add_argument("--local",action="store_true",help="Start the installed local Qwen model")
    args = parser.parse_args()
    with (local_server() if args.local else nullcontext()), ThreadingHTTPServer(("127.0.0.1",args.port),Handler) as server:
        server.local_model = args.local
        url = f"http://127.0.0.1:{server.server_port}/"
        print("CrossBorder Copilot  "+url+"   |   Ctrl+C to stop",flush=True)
        if args.open:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
