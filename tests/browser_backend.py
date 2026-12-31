"""Loopback-only test harness. No real profile or network calls to Drive."""
import json
import sys
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"ha_deploy"))
from server import Store, Server
import oauth
import secrets

def mock_exchange(fields):
    if fields.get("code")!="123456":
        raise oauth.OAuthError("auth")
    return dict(access_token=secrets.token_urlsafe(24),refresh_token=secrets.token_urlsafe(24),expires_in=3600)
oauth.exchange=mock_exchange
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
            return b"[]"
        if command=="mkdir" and path=="deploy:HA-Deploy":
            return b""
        if command=="mkdir" and path.startswith("deploy:HA-Deploy/"):
            return b""
        if command=="lsjson" and path=="deploy:HA-Deploy":
            return b'[{"Name":"packages"}]'
        if command=="lsjson" and path=="deploy:HA-Deploy/packages":
            return json.dumps([dict(Name=k,Size=len(v)) for k,v in MOCK.items()])
        if command=="cat" and path.startswith("deploy:HA-Deploy/packages/"):
            output.write(MOCK[path.split("/")[2]])
            return b""
        if command=="rcat" and path.startswith("deploy:HA-Deploy/archive/") and data==MOCK["aaa.zip"]:
            return b""
        raise AssertionError("Unexpected cloud request")


if __name__=="__main__":
    server=Server(("127.0.0.1",0),Fixture(sys.argv[1]),local=True)
    server.store.connect(dict(access_token=secrets.token_urlsafe(24),refresh_token=secrets.token_urlsafe(24),expires_in=3600),
                         secrets.token_hex(16),secrets.token_urlsafe(24))
    print(server.server_port,flush=True)
    server.serve_forever()
