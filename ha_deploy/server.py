import json
import queue
import signal
import os
import sys
import tempfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from storage import Store, EVENTS, MAX, ROOT
from operations import Operations, BACKGROUND
from packages import Invalid

ASSETS = {"panels.js":"text/javascript", "dashboard.js":"text/javascript", "index.html":"text/html", "app.js":"text/javascript",
          "core.js":"text/javascript", "drive.js":"text/javascript"}


class Server(ThreadingHTTPServer):
    def __init__(self, address, store, local=False):
        self.store = store
        self.ops = Operations(store)
        self.peer = "127.0.0.1" if local else "172.30.32.2"
        super().__init__(address, Handler)

    def server_close(self):
        super().server_close()
        self.ops.jobs.close()

    def verify_request(self, request, address):
        request.settimeout(30)
        return address[0] == self.peer


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, value, status=200, mime="application/json"):
        if not isinstance(value, bytes):
            value = json.dumps(value).encode()
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(value)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(value)

    def do_GET(self):
        name = urlsplit(self.path).path[1:] or "index.html"
        if name not in ASSETS:
            return self.reply({},404)
        self.reply(Path(__file__).with_name(name).read_bytes(),200,ASSETS[name]+"; charset=utf-8")

    def do_POST(self):
        allowed = self.headers.get("X-HA-Deploy") == "1" and self.path.startswith("/service/")
        if self.server.peer == "127.0.0.1":
            allowed = allowed and self.headers.get("Host") in {
                "127.0.0.1:"+str(self.server.server_port), "localhost:"+str(self.server.server_port)}
        if not allowed:
            length = self.headers.get("Content-Length", "")
            if length.isascii() and length.isdecimal() and len(length) <= 5 and int(length) <= 65536:
                self.rfile.read(int(length))
            return self.reply({},403)
        action = self.path[9:]
        # Only the credential-bearing browser requests need an HTTPS origin.
        # The add-on itself stays behind the authenticated Supervisor ingress.
        if action in ("authorize", "connect"):
            try:
                origin = urlsplit(self.headers.get("Origin", ""))
                secure = origin.scheme == "https" and bool(origin.hostname)
            except ValueError:
                secure = False
            if not secure:
                self.close_connection = True
                return self.reply({"error":"secure_origin_required"},403)
        store = self.server.store
        ops = self.server.ops
        binary = action in ("review","reference","createCopy")
        try:
            length = int(self.headers["Content-Length"])
            if not 0 <= length <= (MAX if binary else 65536):
                if action in BACKGROUND:
                    store.log(action,False,error="Превышен размер запроса")
                return self.reply({},413)
            raw = self.rfile.read(length)
            if len(raw) != length:
                raise ValueError()
            if action=="write":
                return self.reply({"error":"denied"},403)
            params = {"base":self.headers.get("X-Base","auto")} if binary else json.loads(raw)
            if not isinstance(params,dict):
                raise ValueError()
            if action=="publish" and params.get("role") not in ("archive","backups"):
                return self.reply({"error":"denied"},403)
            if action=="authorize":
                return self.reply(store.oauth.start(params.get("client_id"),params.get("client_secret")))
            if action in BACKGROUND:
                return self.reply({"job":ops.jobs.submit(action,params,raw if binary else b"")},202)
            if action=="poll":
                status,result=ops.jobs.poll(params["job"])
                return self.reply(result,status,"application/octet-stream" if isinstance(result,bytes) else "application/json")
            if action=="state":
                result=dict(root=ROOT,folders=store.folders(),connected=store.config.exists(),
                            log=store.journal(),limits=store.settings(),jobs=ops.jobs.snapshot())
            elif action=="partial":
                result=ops.partial()
            elif action=="overview":
                result=dict(last=store.overview("last"),catalog=store.overview("catalog") or [])
            elif action=="jobs":
                result={"jobs":ops.jobs.snapshot()}
            elif action=="importEvents":
                result=store.import_events(params["rows"])
            elif action=="records":
                result={"items":store.records(params)}
            elif action=="reports":
                result=ops.reports(params.get("id"))
            elif action=="copies":
                result=ops.copies()
            elif action=="history":
                result={"items":ops.reviews.history()}
            elif action=="event":
                if params["event"] not in EVENTS:
                    raise ValueError()
                result={"log":store.journal(params["event"],params["ok"],ms=params.get("ms",0))}
            elif action=="clear":
                result={"log":store.journal(clear=True)}
            elif action=="folders":
                if not isinstance(params.get("folders"),dict) or set(params["folders"])!=set(store.folders()):
                    raise ValueError()
                return self.reply({"job":ops.jobs.submit("foldersSave",params,b"")},202)
            else:
                return self.reply({},404)
        except queue.Full:
            return self.reply({"error":"busy"},429)
        except Exception as exc:
            return self.reply({"error":"invalid"},400 if isinstance(exc,(ValueError,TypeError,KeyError)) else 500)
        self.reply(result,mime="application/octet-stream" if isinstance(result,bytes) else "application/json")


def serve(server):
    def terminate(*_):
        raise SystemExit(0)
    signal.signal(signal.SIGTERM,terminate)
    with server:
        server.serve_forever()


if __name__ == "__main__":
    os.umask(0o077)
    if sys.argv[1:] == ["--local"]:
        with tempfile.TemporaryDirectory() as folder:
            serve(Server(("127.0.0.1",8099),Store(folder),local=True))
    else:
        directory = Path("/data/ha_deploy")
        directory.mkdir(mode=0o700,exist_ok=True)
        if os.getuid() == 0:
            os.chown(directory,65534,65534)
            os.setgroups([])
            os.setgid(65534)
            os.setuid(65534)
        serve(Server(("0.0.0.0",8099),Store(directory)))
