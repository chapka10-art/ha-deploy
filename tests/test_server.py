import http.client
import json
import tempfile
import threading
import unittest
import time
from unittest.mock import patch
from server import Server
from storage import Store


class HTTPTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Store(temp.name)
        self.server = Server(("127.0.0.1",0),self.store,local=True)
        threading.Thread(target=self.server.serve_forever,daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def request(self,path,payload=None,headers=None):
        client = http.client.HTTPConnection(*self.server.server_address,timeout=3)
        client.request("GET" if payload is None else "POST",path,None if payload is None else json.dumps(payload),
                       {"X-HA-Deploy":"1"} if headers is None else headers)
        res = client.getresponse()
        data = res.read()
        client.close()
        return res.status,data

    def test_oauth_transport_only(self):
        for action in ("authorize", "connect"):
            for origin in ("", "http://ha.test", "null"):
                code,_ = self.request("/service/"+action, {}, {"X-HA-Deploy":"1", "Origin":origin})
                self.assertEqual(code,403)
        code,_ = self.request("/service/state", {}, {"X-HA-Deploy":"1", "Origin":"http://ha.test"})
        self.assertEqual(code,200)
        with patch.object(self.store.oauth, "start", return_value={"session":"fixture"}) as start:
            code,_ = self.request("/service/authorize", {}, {"X-HA-Deploy":"1", "Origin":"https://ha.test"})
            self.assertEqual(code,200)
            start.assert_called_once()

    def test_isolation(self):
        self.store.config.write_text("hidden-value")
        for path in ("/server.py","/drive.conf","/../deploy.sqlite","/data","/service/state"):
            self.assertEqual(self.request(path)[0],404)
        self.assertEqual(self.request("/service/state",{},{} )[0],403)
        self.assertEqual(self.request("/service/state",{},{"X-HA-Deploy":"1","Host":"invalid"})[0],403)
        self.assertNotIn(b"hidden-value",self.request("/service/state",{})[1])
        self.assertEqual(self.request("/service/exec",{})[0],404)

    def test_repeat_http_and_report(self):
        started=threading.Event()
        release=threading.Event()
        def paused(*args):
            started.set()
            release.wait(3)
            return {"files":[]}
        with patch.object(self.server.ops.jobs,"dispatch",side_effect=paused):
            status,first=self.request("/service/health",{})
            self.assertEqual(status,202)
            self.assertTrue(started.wait(1))
            self.assertEqual(self.request("/service/health",{}),(202,first))
            self.assertEqual(self.request("/service/state",{})[0],200)
            self.assertEqual(len(json.loads(self.request("/service/jobs",{})[1])["jobs"]),1)
            release.set()
            for _ in range(100):
                status,result=self.request("/service/poll",json.loads(first))
                if status!=202:
                    break
                time.sleep(.01)
            self.assertEqual(status,200)
            ident=json.loads(first)["job"]
            report=json.loads(self.request("/service/reports",{"id":ident})[1])
            self.assertIn(ident,report["body"])
            status,again=self.request("/service/health",{})
            self.assertEqual(status,202)
            self.assertNotEqual(first,again)

    def test_endpoints(self):
        self.assertEqual(self.request("/")[0],200)
        self.assertEqual(self.request("/service/event",{"event":"diag","ok":True})[0],200)
        state=json.loads(self.request("/service/state",{})[1])
        self.assertEqual(state["log"][0][1],"diag")
        self.assertEqual(self.request("/service/folders",{"folders":{}})[0],400)
        self.assertEqual(self.request("/service/clear",{})[1],b'{"log": []}')

    def test_raw_upload_and_packages_publish_forbidden(self):
        for role in ("packages","archive","reports","backups"):
            self.assertEqual(self.request("/service/write",{},{"X-HA-Deploy":"1","X-Folder":role})[0],403)
        self.assertEqual(self.request("/service/publish",{"role":"packages"})[0],403)
        self.assertEqual(self.server.ops.jobs.snapshot(),[])
