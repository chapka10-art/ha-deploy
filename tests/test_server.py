import http.client
import json
import tempfile
import threading
import unittest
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

    def test_isolation(self):
        self.store.config.write_text("hidden-value")
        for path in ("/server.py","/drive.conf","/../deploy.sqlite","/data","/service/state"):
            self.assertEqual(self.request(path)[0],404)
        self.assertEqual(self.request("/service/state",{},{} )[0],403)
        self.assertEqual(self.request("/service/state",{},{"X-HA-Deploy":"1","Host":"invalid"})[0],403)
        self.assertNotIn(b"hidden-value",self.request("/service/state",{})[1])
        self.assertEqual(self.request("/service/exec",{})[0],404)

    def test_endpoints(self):
        self.assertEqual(self.request("/")[0],200)
        self.assertEqual(self.request("/service/event",{"event":"diag","ok":True})[0],200)
        state=json.loads(self.request("/service/state",{})[1])
        self.assertEqual(state["log"][0][1],"diag")
        self.assertEqual(self.request("/service/folders",{"folders":{}})[0],400)
        self.assertEqual(self.request("/service/clear",{})[1],b'{"log": []}')
