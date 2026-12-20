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
class DriveError(Exception):
    pass


ACTIONS = ("health", "testwrite", "probe", "review", "reference", "select", "publish", "retrieve", "connect", "disconnect", "folders", "init", "list", "read", "write")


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

    def journal(self, action=None, ok=True, clear=False, detail=""):
        with closing(sqlite3.connect(self.db)) as db, db:
            if clear:
                db.execute("DELETE FROM journal")
            if action is not None:
                if action not in EVENTS + ACTIONS or type(ok) is not bool:
                    raise ValueError("event")
                if detail and not re.fullmatch(r"[a-z0-9_=, -]{1,120}",detail):
                    raise ValueError("detail")
                if detail:
                    action += " "+detail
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
            raise DriveError("disconnected")
        cmd = ["rclone", "--config", str(profile), "--drive-skip-shortcuts",
               "--retries", "1", "--low-level-retries", "2", *args]
        try:
            proc = subprocess.run(cmd, input=data, timeout=120, check=True,
                                  stdout=output or subprocess.PIPE, stderr=subprocess.PIPE,
                                  env={"HOME":str(self.path), "PATH":"/usr/bin:/bin"})
        except subprocess.CalledProcessError as error:
            message = (error.stderr or b"").lower()
            for reason, markers in (
                ("auth", (b"invalid_grant", b"refresh token", b"401", b"expired", b"unauthorized")),
                ("denied", (b"403", b"permission", b"not found", b"404")),
                ("network", (b"timeout", b"dial tcp", b"connection", b"no such host")),
            ):
                if any(marker in message for marker in markers):
                    raise DriveError(reason) from None
            raise DriveError("cloud") from None
        except subprocess.TimeoutExpired:
            raise DriveError("network") from None
        except FileNotFoundError:
            raise DriveError("rclone") from None
        return proc.stdout

    def health(self):
        rows = json.loads(self.run("lsjson","deploy:","--dirs-only","--max-depth","1"))
        names = [row["Name"] for row in rows]
        if names.count(self.folders()["packages"]) != 1:
            raise DriveError("folder")
        return self.execute("list","packages",catalog=True)

    def execute(self, action, role, name="", data=b"", catalog=False):
        folders = self.folders()
        if action == "init":
            for folder in folders.values():
                self.run("mkdir", "deploy:"+folder)
            return {}
        base = "deploy:"+folders[role]
        if action in ("write","zip"):
            if role == "archive" and action != "zip":
                raise ValueError("archive")
            if not 0 < len(data) <= MAX:
                raise ValueError("size")
            suffix = ".zip" if action=="zip" else ".txt" if role == "reports" else ".json"
            filename = datetime.now(timezone.utc).strftime("ha-deploy-%Y%m%d-%H%M%S-")+uuid.uuid4().hex+suffix
            self.run("rcat", base+"/"+filename, "--size", str(len(data)), data=data)
            return {"name":filename}
        rows = json.loads(self.run("lsjson", base, "--files-only", "--max-depth", "1",
                                   "--no-mimetype", "--no-modtime"))
        if catalog:
            rows = [r for r in rows if r["Name"].lower().endswith(".zip")]
        files = [{"name":r["Name"], "size":r["Size"]} for r in rows
                 if catalog or (valid_name(r["Name"]) and 0 <= r["Size"] <= MAX)]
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
