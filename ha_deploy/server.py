import json
import os
import sys
import tempfile
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from storage import Store, ACTIONS, EVENTS, MAX, ROOT

ASSETS = {"index.html":"text/html", "app.js":"text/javascript",
          "core.js":"text/javascript", "drive.js":"text/javascript"}


class Server(HTTPServer):
    def __init__(self, address, store, local=False):
        self.store = store
        self.peer = "127.0.0.1" if local else "172.30.32.2"
        super().__init__(address, Handler)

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
        store = self.server.store
        try:
            length = int(self.headers["Content-Length"])
            if not 0 <= length <= (MAX if action=="write" else 65536):
                return self.reply({},413)
            raw = self.rfile.read(length)
            if len(raw) != length:
                raise ValueError()
            params = {} if action=="write" else json.loads(raw)
            if not isinstance(params,dict):
                raise ValueError()
            if action == "state":
                result = dict(root=ROOT, folders=store.folders(), connected=store.config.exists(),
                              log=store.journal())
            elif action == "event":
                if params["event"] not in EVENTS:
                    raise ValueError()
                result = {"log":store.journal(params["event"],params["ok"])}
            elif action == "clear":
                result = {"log":store.journal(clear=True)}
            elif action == "folders":
                result = {"folders":store.folders(params["folders"])}
            elif action == "connect":
                store.connect(params["token"])
                result = {}
            elif action == "disconnect":
                store.config.unlink(missing_ok=True)
                result = {}
            elif action in ("list","read","write","init"):
                role = self.headers.get("X-Folder") if action=="write" else params.get("role")
                result = store.execute(action,role,params.get("name"),raw)
            else:
                return self.reply({},404)
            if action in ACTIONS:
                store.journal(action)
        except Exception as exc:
            if action in ACTIONS:
                store.journal(action,False)
            reason = "invalid" if isinstance(exc,(ValueError,TypeError,KeyError)) else "cloud"
            return self.reply({"error":reason},400 if reason=="invalid" else 502)
        self.reply(result,mime="application/octet-stream" if action=="read" else "application/json")


if __name__ == "__main__":
    os.umask(0o077)
    if sys.argv[1:] == ["--local"]:
        with tempfile.TemporaryDirectory() as folder:
            Server(("127.0.0.1",8099),Store(folder),local=True).serve_forever()
    else:
        directory = Path("/data/ha_deploy")
        directory.mkdir(mode=0o700,exist_ok=True)
        if os.getuid() == 0:
            os.chown(directory,65534,65534)
            os.setgroups([])
            os.setgid(65534)
            os.setuid(65534)
        Server(("0.0.0.0",8099),Store(directory)).serve_forever()
