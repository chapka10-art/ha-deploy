import json
import sqlite3
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from contextlib import closing
from operations import Operations
from storage import Store, DriveError
from test_packages import sample
from packages import digest,verify


class OperationsTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store=Store(temp.name)
        self.ops=Operations(self.store)
        self.jobs=self.ops.jobs
        self.addCleanup(self.jobs.close)

    def wait(self,key,status=200):
        for _ in range(500):
            code,result=self.jobs.poll(key)
            if code!=202:
                self.assertEqual(code,status,str(result)[:100])
                self.assertTrue(self.ops.reports(key)["body"])
                return result
            time.sleep(.01)
        self.fail("job stalled")

    def test_duplicates_and_failure(self):
        gate=threading.Event()
        with patch.object(self.jobs,"dispatch",side_effect=lambda *a:gate.wait(2) and {}):
            first=self.jobs.submit("health",{},b"")
            self.assertEqual(first,self.jobs.submit("health",{},b""))
            self.assertEqual(len(self.jobs.snapshot()),1)
            gate.set()
            self.wait(first)
        new=self.jobs.submit("health",{},b"")
        self.assertNotEqual(first,new)
        self.assertEqual(self.wait(new,502)["error"],"disconnected")
        self.assertEqual(self.jobs.snapshot(),[])
        self.jobs.timeout=0
        self.assertEqual(self.wait(self.jobs.submit("health",{},b""),400)["error"],"timeout")

    def test_offline_copy_and_restore(self):
        raw=json.dumps(dict(project="Test",version="2.0.0",format="ha_deploy/1",
                            entries=[dict(name="file.js",data="YQ==")],hashes={"file.js":digest(b"a")})).encode()
        key=self.wait(self.jobs.submit("createCopy",{},raw))["id"]
        self.wait(self.jobs.submit("uploadCopy",{"id":key},b""),502)
        self.assertEqual(self.ops.copies()["items"][0]["id"],key)
        restored=self.wait(self.jobs.submit("restoreCopy",{"id":key},b""))
        self.assertEqual(verify(restored)[1],{"file.js":b"a"})
        other=self.wait(self.jobs.submit("createCopy",{},sample()))["id"]
        diff=self.wait(self.jobs.submit("compareCopies",dict(id=other,base=key),b""))
        self.assertEqual(diff["counts"]["removed"],1)
        self.assertEqual(self.store.records({"type":"compareCopies","status":"1"})[0]["project"],"Demo")
        with closing(sqlite3.connect(self.store.db)) as db,db:
            db.execute("UPDATE packages SET raw=? WHERE id=?",(b"damaged",key))
        self.wait(self.jobs.submit("verifyCopy",{"id":key},b""),422)

    def test_reports_redaction_and_persistence(self):
        self.store.config.write_text("sensitive-example")
        with patch.object(self.store,"run",side_effect=RuntimeError("sensitive-example")):
            key=self.jobs.submit("diagnose",{"write":True},b"")
            body=self.wait(key)["body"]
        self.assertIn("SQLite",body)
        self.assertNotIn("sensitive-example",body)
        second=Operations(Store(self.store.path))
        self.addCleanup(second.jobs.close)
        self.assertEqual(second.reports(key)["body"],body)
        self.assertEqual(len(second.store.records({"status":"0"})),1)
        self.assertFalse(second.store.records({"date":"2000-01-01"}))

    def test_limits_and_retry(self):
        self.store.settings({**self.store.settings(),"files":1})
        self.assertEqual(self.wait(self.jobs.submit("review",{"base":"auto"},sample()),422)["error"],"limits")
        with patch.object(self.store,"_run",side_effect=[DriveError("network"),b"[]"]) as run:
            self.assertEqual(self.store.run("lsjson","deploy:"),b"[]")
            self.assertEqual(run.call_count,2)
        with patch.object(self.store,"_run",side_effect=DriveError("network")) as run:
            with self.assertRaises(DriveError):
                self.store.run("rcat","deploy:HA-Deploy/reports/x")
            self.assertEqual(run.call_count,1)

    def test_interrupted_job(self):
        with closing(sqlite3.connect(self.store.db)) as db,db:
            db.execute("INSERT INTO pending VALUES('interrupted','uploadCopy',datetime('now'))")
        second=Operations(Store(self.store.path))
        self.addCleanup(second.jobs.close)
        self.assertIn("остановлен",second.reports("interrupted")["body"])
        self.assertEqual(second.store.records({})[0]["ok"],0)

    def test_full_diagnostics(self):
        self.store.config.touch()
        def fake(cmd,path,*args,**kwargs):
            if path=="deploy:HA-Deploy":
                return json.dumps([{"Name":k} for k in self.store.folders()])
            if cmd=="rcat":
                self.assertTrue(path.startswith("deploy:HA-Deploy/reports/"))
                self.assertNotIn(b"secret",kwargs["data"])
                return b""
            return b"[]"
        with patch.object(self.store,"run",side_effect=fake):
            r=self.wait(self.jobs.submit("diagnose",{"write":True},b""))
            self.assertIn("тестовый отчёт записан",r["body"])
            self.assertIn("Чтение archive: доступно",r["body"])
            self.wait(self.jobs.submit("sendReport",{"id":r["id"]},b""))
            self.assertEqual(self.store.records({})[0]["ok"],1)

    def test_migration(self):
        with tempfile.TemporaryDirectory() as d:
            with closing(sqlite3.connect(d+"/deploy.sqlite")) as db,db:
                db.execute("CREATE TABLE journal(ts TEXT, action TEXT, ok INTEGER)")
                db.execute("INSERT INTO journal VALUES('2026-01-01','compare',1)")
            rec=Store(d).records({})[0]
            self.assertEqual(rec["action"],"compare")
            self.assertTrue(rec["id"])

    def test_scan_checkpoint_and_restart(self):
        data=sample()
        rows=[dict(name=f"demo-{n}.zip",size=len(data)) for n in range(31)]
        called=[]
        def fetch(role,row):
            called.append(row["name"])
            return data
        def expire(percent):
            if len(called)==5:
                raise TimeoutError()
        with patch.object(self.store,"health",return_value={"files":rows}), patch.object(self.store,"read_known",side_effect=fetch):
            with self.assertRaises(TimeoutError):
                self.ops.scan(expire)
        self.assertEqual(self.ops.partial()["done"],5)
        second=Operations(Store(self.store.path))
        self.addCleanup(second.jobs.close)
        with patch.object(second.store,"read_known",side_effect=fetch):
            result=second.scan(lambda _:None)
            self.assertFalse(result["complete"])
            while not result["complete"]:
                result=second.scan(lambda _:None)
        self.assertEqual(called,[r["name"] for r in rows])
        self.assertEqual(len(result["catalog"]),31)
        self.assertEqual(second.store.overview("catalog"),result["catalog"])
        self.assertEqual(second.partial()["total"],0)

    def test_scan_profile_change_discards_partial(self):
        files=[dict(name=f"file-{n}.zip",size=0) for n in range(20)]
        with patch.object(self.store,"health",return_value={"files":files}):
            self.ops.scan(lambda _:None)
        self.assertEqual(self.ops.partial()["done"],12)
        self.ops.dispatch("disconnect",{},b"",lambda _:None)
        self.assertEqual(self.ops.partial()["total"],0)
