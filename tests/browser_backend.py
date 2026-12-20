"""Loopback-only test harness. No real profile or network calls to Drive."""
import json
import sys
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"ha_deploy"))
from server import Store, Server
from test_packages import sample

MOCK = {
    "zzz.zip": sample("1.9.0"),
    "aaa.zip": sample("1.10.0",{
        "views/main.yaml":b"title: Updated\n",
        "asset.svg":b'<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32"><circle cx="16" cy="16" r="10"/></svg>',
        "large.yaml":b"line\n"*1200+b"last-line",
        "static.js":b"document.title='EXECUTED'",
    }),
    "broken.zip":b"invalid",
    **{f"bad-{n}.zip":b"invalid" for n in range(13)}
}


class Fixture(Store):
    def run(self, *args, config=None, data=None, output=None):
        command,path = args[:2]
        if command=="lsjson" and path=="deploy:":
            return b'[{"Name":"packages"}]'
        if command=="lsjson" and path=="deploy:packages":
            return json.dumps([dict(Name=k,Size=len(v)) for k,v in MOCK.items()])
        if command=="cat" and path.startswith("deploy:packages/"):
            output.write(MOCK[path.split("/")[1]])
            return b""
        if command=="rcat" and path.startswith("deploy:archive/") and data==MOCK["aaa.zip"]:
            return b""
        raise AssertionError("Unexpected cloud request")


if __name__=="__main__":
    server=Server(("127.0.0.1",0),Fixture(sys.argv[1]),local=True)
    print(server.server_port,flush=True)
    server.serve_forever()
