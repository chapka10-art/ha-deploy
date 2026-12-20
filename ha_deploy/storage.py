"""Private state and a fixed set of Google Drive operations."""
import json
import os
import re
import sqlite3
import subprocess
import tempfile
import uuid
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

ROOT = "1yKuR5JZwwc2zT0An0MV_Gis_wRwM6Spt"
ROLES = ("packages", "backups", "reports", "archive")
MAX = 29 * 1024 * 1024
EVENTS = ("compare", "verify", "hashes", "backup", "restore", "diag")
ACTIONS = ("connect", "disconnect", "folders", "init", "list", "read", "write")


def valid_name(value):
    return isinstance(value, str) and re.fullmatch(r"[\w-][\w .-]{0,127}", value) and value[-1] not in " ."


class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.path.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.config = self.path / "drive.conf"
        self.db = self.path / "deploy.sqlite"
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS folders(role TEXT PRIMARY KEY, name TEXT)")
            db.execute("CREATE TABLE IF NOT EXISTS journal(ts TEXT, action TEXT, ok INTEGER)")
            db.executemany("INSERT OR IGNORE INTO folders VALUES (?,?)", [(r,r) for r in ROLES])

    def folders(self, names=None):
        with closing(sqlite3.connect(self.db)) as db, db:
            if names is not None:
                if (not isinstance(names, dict) or set(names) != set(ROLES)
                        or not all(valid_name(n) for n in names.values())
                        or len({n.casefold() for n in names.values()}) != len(ROLES)):
                    raise ValueError("folders")
                db.executemany("UPDATE folders SET name=? WHERE role=?", [(names[r],r) for r in ROLES])
            return dict(db.execute("SELECT role,name FROM folders"))

    def journal(self, action=None, ok=True, clear=False):
        with closing(sqlite3.connect(self.db)) as db, db:
            if clear:
                db.execute("DELETE FROM journal")
            if action is not None:
                if action not in EVENTS + ACTIONS or type(ok) is not bool:
                    raise ValueError("event")
                db.execute("INSERT INTO journal VALUES(datetime('now'),?,?)", (action,ok))
                db.execute("DELETE FROM journal WHERE rowid NOT IN "
                           "(SELECT rowid FROM journal ORDER BY rowid DESC LIMIT 1000)")
            return db.execute("SELECT * FROM journal ORDER BY rowid DESC LIMIT 100").fetchall()

    def connect(self, token):
        if not isinstance(token, dict) or not all(
            isinstance(token.get(k), str) and 0 < len(token[k]) <= 8192
            for k in ("access_token", "refresh_token", "expiry")
        ):
            raise ValueError("oauth")
        clean = {k:token[k] for k in ("access_token", "refresh_token", "expiry")}
        clean["token_type"] = "Bearer"
        tmp = self.path / "pending.conf"
        tmp.write_text("[deploy]\ntype = drive\nroot_folder_id = "+ROOT+
                       "\ntoken = "+json.dumps(clean)+"\n", encoding="utf-8")
        try:
            self.run("lsjson", "deploy:", "--dirs-only", "--max-depth", "1", config=tmp)
            os.replace(tmp, self.config)
        finally:
            tmp.unlink(missing_ok=True)

    def run(self, *args, config=None, data=None, output=None):
        profile = config or self.config
        if not profile.exists():
            raise ValueError("connect")
        cmd = ["rclone", "--config", str(profile), "--drive-skip-shortcuts",
               "--retries", "1", "--low-level-retries", "2", *args]
        proc = subprocess.run(cmd, input=data, timeout=120, check=True,
                              stdout=output or subprocess.PIPE, stderr=subprocess.DEVNULL,
                              env={"HOME":str(self.path), "PATH":"/usr/bin:/bin"})
        return proc.stdout

    def execute(self, action, role, name="", data=b""):
        folders = self.folders()
        if action == "init":
            for folder in folders.values():
                self.run("mkdir", "deploy:"+folder)
            return {}
        base = "deploy:"+folders[role]
        if action == "write":
            if not 0 < len(data) <= MAX:
                raise ValueError("size")
            suffix = ".txt" if role == "reports" else ".json"
            filename = datetime.now(timezone.utc).strftime("ha-deploy-%Y%m%d-%H%M%S-")+uuid.uuid4().hex+suffix
            self.run("rcat", base+"/"+filename, "--size", str(len(data)), data=data)
            return {"name":filename}
        rows = json.loads(self.run("lsjson", base, "--files-only", "--max-depth", "1",
                                   "--no-mimetype", "--no-modtime"))
        files = [{"name":r["Name"], "size":r["Size"]} for r in rows
                 if valid_name(r["Name"]) and 0 <= r["Size"] <= MAX]
        if action == "list":
            return {"files":sorted(files,key=lambda f:f["name"],reverse=True)}
        matches = [f for f in files if f["name"] == name]
        if action != "read" or len(matches) != 1:
            raise ValueError("file")
        with tempfile.TemporaryFile(dir=self.path) as out:
            self.run("cat", base+"/"+name, "--count", str(MAX+1), output=out)
            out.seek(0)
            raw = out.read(MAX+1)
        if len(raw) != matches[0]["size"]:
            raise ValueError("size")
        return raw
