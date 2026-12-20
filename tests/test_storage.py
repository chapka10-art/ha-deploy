import json
import tempfile
import unittest
from unittest.mock import patch
from storage import Store, ROOT, MAX


class StorageTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Store(temp.name)

    def test_persistence(self):
        names = self.store.folders()
        names["reports"] = "Отчёты"
        self.store.folders(names)
        self.store.journal("backup")
        again = Store(self.store.path)
        self.assertEqual(again.folders(), names)
        self.assertEqual(again.journal()[0][1:], ("backup",1))
        self.assertEqual(again.journal(clear=True), [])
        with self.assertRaises(ValueError):
            again.journal("secret")

    def test_paths(self):
        for name in ("../a", "foo:bar", "a/b", "a\\b", "ARCHIVE", "a\nb", ""):
            with self.assertRaises(ValueError):
                self.store.folders(dict(self.store.folders(), packages=name))
        with self.assertRaises(ValueError):
            self.store.execute("write","packages",data=b"x"*(MAX+1))

    def test_profile(self):
        with patch.object(self.store,"run"):
            self.store.connect(dict(access_token="fake",refresh_token="fake",expiry="fake",
                                    other="\n[remote]"))
        profile = self.store.config.read_text()
        self.assertIn(ROOT,profile)
        self.assertNotIn("[remote]",profile)
        with patch("storage.subprocess.run") as run:
            self.store.execute("init",None)
            self.assertEqual(run.call_count,4)
            self.assertIn("--drive-skip-shortcuts",run.call_args.args[0])

    def test_cloud(self):
        with patch.object(self.store,"run") as run:
            self.store.execute("write","reports",data=b"test")
            self.assertTrue(run.call_args.args[1].startswith("deploy:reports/"))
            self.assertEqual(run.call_args.kwargs["data"], b"test")
            rows = [{"Name":"sample.json","Size":3}]
            run.return_value = json.dumps(rows)
            self.assertEqual(self.store.execute("list","packages")["files"][0]["size"],3)
            with self.assertRaises(ValueError):
                self.store.execute("read","packages","../other")
            run.return_value = json.dumps(rows*2)
            with self.assertRaises(ValueError):
                self.store.execute("read","packages","sample.json")
            def fake(*args, **kwargs):
                if args[0]=="cat":
                    kwargs["output"].write(b"abc")
                return json.dumps(rows)
            run.side_effect = fake
            self.assertEqual(self.store.execute("read","packages","sample.json"),b"abc")
