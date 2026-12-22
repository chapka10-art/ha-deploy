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
            self.store.connect(dict(access_token="fake",refresh_token="fake",expires_in=3600,
                                    other="\n[remote]"),"a"*32,"b"*32)
        profile = self.store.config.read_text()
        self.assertIn("type = yandex",profile)
        self.assertNotIn("[remote]",profile)
        with patch("storage.subprocess.run") as run:
            self.store.execute("init",None)
            self.assertEqual(run.call_count,3)
            self.assertIn("--yandex-app-folder",run.call_args.args[0])

    def test_cloud(self):
        with patch.object(self.store,"run") as run:
            self.store.execute("write","reports",data=b"test")
            self.assertTrue(run.call_args.args[1].startswith("deploy:HA-Deploy/reports/"))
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

    def test_scopes_and_input_protection(self):
        with patch.object(self.store,"run") as run:
            self.store.execute("init",None)
            self.assertEqual({c.args[1] for c in run.call_args_list},
                             {"deploy:HA-Deploy/reports","deploy:HA-Deploy/archive","deploy:HA-Deploy/backups"})
            run.reset_mock()
            for action,role in (("write","packages"),("zip","packages"),("write","backups"),
                                ("zip","reports"),("write","archive")):
                with self.assertRaises(ValueError):
                    self.store.execute(action,role,data=b"test")
            run.assert_not_called()
        names=self.store.folders()
        self.store.folders(dict(names,packages="Inbox"))
        for folder in ("PACKAGES","inbox","archive"):
            with self.assertRaises(ValueError):
                self.store.folders(dict(names,packages="Incoming",reports=folder))

    def test_oauth_scope_is_fixed(self):
        with patch("storage.subprocess.run") as run:
            self.store.connect(dict(access_token="fake",refresh_token="fake",expires_in=3600,scope="drive"),"a"*32,"b"*32)
            cmd=run.call_args.args[0]
            self.assertEqual("--yandex-app-folder" in cmd,True)
            self.assertIn("app_folder = true\n",self.store.config.read_text())
            self.assertNotIn("fake",str(cmd))
