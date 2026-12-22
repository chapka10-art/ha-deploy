import json
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from packages import Invalid, digest
from reviews import Reviews
from storage import Store, DriveError
from test_packages import sample


class ReviewTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Store(temp.name)
        self.review = Reviews(self.store)

    def test_persistent_comparison_and_approval(self):
        a = self.review.process(sample("1.9.0"))
        b = Reviews(self.store).process(sample("1.10.0",{"views/main.yaml":b"title: New"}),"auto")
        self.assertEqual(b["relation"],"newer")
        self.assertEqual(b["base"],a["id"])
        self.assertEqual(b["counts"]["changed"],1)
        self.assertEqual(b["counts"]["removed"],1)
        self.assertEqual(self.review.call("retrieve",a,b""),sample("1.9.0"))
        with self.assertRaises(Invalid):
            self.review.process(b"garbage")
        self.assertEqual(len(self.review.history()),2)
        with patch.object(self.store,"run") as run:
            with self.assertRaises(ValueError):
                self.store.execute("write","archive",data=b"bad")
            with self.assertRaises(Invalid):
                self.review.call("publish",dict(id="bad",role="archive"),b"")
            run.assert_not_called()
            self.review.call("publish",dict(id=a["id"],role="archive"),b"")
            self.assertTrue(run.call_args.args[1].endswith(".zip"))
            self.assertEqual(run.call_args.kwargs["data"],sample("1.9.0"))

    def test_reference_and_cloud_replacement(self):
        ref = self.review.call("reference",{},sample())
        with self.assertRaises(Invalid):
            self.review.call("retrieve",ref,b"")
        with patch.object(self.store,"execute",return_value=sample()) as remote:
            p = dict(name="test.zip",base=ref["id"])
            p.update(self.review.call("probe",p,b""))
            remote.return_value=sample("2.0.0")
            with self.assertRaisesRegex(Invalid,"stale"):
                self.review.call("select",p,b"")
            remote.return_value=sample()
            self.assertEqual(self.review.call("select",p,b"")["counts"]["same"],2)
            self.assertEqual(self.review.call("retrieve",ref,b""),sample())

    def test_backup(self):
        raw=json.dumps(dict(format="ha_deploy/1",hashes={"a.js":digest(b"a")},
                            entries=[dict(name="a.js",data="YQ==")])).encode()
        key=self.review.call("reference",{},raw)["id"]
        result=self.review.process(sample(),key)
        self.assertEqual(result["counts"]["removed"],1)

    def test_cloud_catalog_limits(self):
        rows=[{"Name":"a.zip","Size":20}]*2+[{"Name":"huge.zip","Size":40000000},
             {"Name":"file.txt","Size":17},{"Name":"fine.zip","Size":1000}]
        with patch.object(self.store,"run",side_effect=[b'[{"Name":"packages"}]',json.dumps(rows)]):
            result=self.review.call("health",{},b"")
            self.assertEqual(len(result["files"]),4)
            self.assertEqual(result["rejected"],3)
            self.assertEqual(sorted(r.get("issue","") for r in result["files"]),["","duplicate","duplicate","size"])

    def test_drive_checks(self):
        with patch.object(self.store,"run",side_effect=[b'[{"Name":"packages"}]',b'[]']):
            self.assertEqual(self.store.health(),{"files":[]})
        with patch.object(self.store,"run") as run:
            self.review.call("testwrite",{},b"")
            self.assertTrue(run.call_args.args[1].startswith("deploy:HA-Deploy/reports/"))
        self.store.config.touch()
        for error,reason in [(b"invalid_grant secret","auth"),(b"dial tcp secret","network"),
                             (b"403 secret","denied")]:
            with patch.object(self.store,"refresh"), patch("storage.subprocess.run",side_effect=subprocess.CalledProcessError(1,[],stderr=error)):
                with self.assertRaisesRegex(DriveError,"^"+reason+"$"):
                    self.store.health()

    def test_auto_reference_uses_version_not_arrival(self):
        older=self.review.process(sample("1.10.0"))
        self.review.process(sample("1.9.9"))
        self.review.process(sample("2.0.0"))
        self.review.process(sample("1.11.0",{"x.css":b"alternate"}))
        selected=self.review.process(sample("1.11.0"),"auto")
        self.assertEqual(selected["base"],older["id"])
        self.assertEqual(self.review.process(sample("0.1.0"),"auto")["base"],"")
        self.assertEqual(self.review.process(sample("0.1.0"),older["id"])["base"],older["id"])
