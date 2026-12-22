import http.client
import json
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import Mock

from server import ASSETS, Server
from storage import Store

BASE = Path(__file__).resolve().parents[1]


@contextmanager
def process(root):
    # Local-only HTTP worker with the same private data directory on each start.
    source = """import sys,threading
from server import Server,Store
with Server(('127.0.0.1',0),Store(sys.argv[1]),local=True) as server:
    threading.Thread(target=server.serve_forever,daemon=True).start()
    print(server.server_port,flush=True)
    sys.stdin.readline()
    server.shutdown()
"""
    with subprocess.Popen([sys.executable,"-B","-c",source,root],cwd=BASE/"ha_deploy",
                          stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True) as child:
        try:
            port=int(child.stdout.readline())
            def request(action,p):
                for _ in range(150):
                    client=http.client.HTTPConnection("127.0.0.1",port,timeout=5)
                    client.request("POST","/service/"+action,
                                   p if isinstance(p,bytes) else json.dumps(p),{"X-HA-Deploy":"1"})
                    response=client.getresponse()
                    result=json.loads(response.read())
                    client.close()
                    if response.status==200:
                        return result
                    if response.status!=202:
                        raise AssertionError(result)
                    action,p="poll",{"job":result["job"]}
                    time.sleep(.02)
                raise AssertionError("timeout")
            yield request
        finally:
            child.communicate("\n",timeout=10)


class ReleaseTests(unittest.TestCase):
    def test_process_restart(self):
        with tempfile.TemporaryDirectory() as root:
            with process(root) as post:
                state=post("state",{})
                folders=dict(state["folders"],packages="Incoming")
                limits=dict(state["limits"],files=60)
                post("folders",{"folders":folders})
                post("limitsSave",{"limits":limits})
                post("importEvents",{"rows":[["2026-01-03T02:03:04.000Z","verify",True]]})
                key=post("createCopy",(BASE/"examples/demo-1.0.0.zip").read_bytes())["id"]
                report=post("diagnose",{})
            with process(root) as post:
                state=post("state",{})
                self.assertEqual(state["folders"],folders)
                self.assertEqual(state["limits"],limits)
                self.assertEqual(post("reports",{"id":report["id"]}),report)
                self.assertEqual(post("copies",{})["items"][0]["id"],key)
                self.assertEqual(post("verifyCopy",{"id":key})["manifest"]["version"],"1.0.0")
                self.assertTrue(post("records",{"date":"2026-01-03"})["items"])

    def test_ingress_peer(self):
        with tempfile.TemporaryDirectory() as root, Server(("127.0.0.1",0),Store(root)) as server:
            self.assertTrue(server.verify_request(Mock(),("172.30.32.2",443)))
            self.assertFalse(server.verify_request(Mock(),("127.0.0.1",443)))
            self.assertFalse(server.verify_request(Mock(),("192.0.2.1",443)))

    def test_image_context(self):
        path=BASE/"ha_deploy"
        allowed={s[1:] for s in (path/".dockerignore").read_text().splitlines() if s.startswith("!")}
        copied=next(s.split()[1:-1] for s in (path/"Dockerfile").read_text().splitlines() if s.startswith("COPY ") and "--from=" not in s)
        self.assertEqual(set(copied),allowed-{"Dockerfile"})
        self.assertTrue(set(ASSETS)<=set(copied))
        self.assertTrue(all((path/name).is_file() for name in copied))
        self.assertFalse(any(name.endswith((".py",".conf",".yaml")) for name in ASSETS))
