"""Private state and a fixed set of Yandex Disk operations."""
import json
import os
import re
import sqlite3
import subprocess
import tempfile
import uuid
import time
import threading
import configparser
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

ROOT = "HA-Deploy"
ROLES = ("packages", "backups", "reports", "archive")
SCOPE = "cloud_api:disk.app_folder"
OUTPUTS = ("backups","reports","archive")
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
        self.execution = threading.local()
        from oauth import Sessions
        self.oauth=Sessions()
        self.profile_lock=threading.RLock()
        os.chmod(self.path,0o700)
        self.config = self.path / "yandex.conf"
        self.db = self.path / "deploy.sqlite"
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS folders(role TEXT PRIMARY KEY, name TEXT)")
            db.execute("CREATE TABLE IF NOT EXISTS journal(ts TEXT, action TEXT, ok INTEGER)")
            columns = {row[1] for row in db.execute("PRAGMA table_info(journal)")}
            for col in ("id","project","revision","milliseconds","result","error"):
                if col not in columns:
                    db.execute("ALTER TABLE journal ADD COLUMN "+col+(" INTEGER DEFAULT 0" if col=="milliseconds" else " TEXT DEFAULT ''"))
            db.execute("UPDATE journal SET id=lower(hex(randomblob(16))) WHERE id=''")
            db.execute("CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value INTEGER)")
            db.execute("CREATE TABLE IF NOT EXISTS reports(id TEXT PRIMARY KEY,ts TEXT,action TEXT,body TEXT)")
            db.execute("CREATE TABLE IF NOT EXISTS pending(id TEXT PRIMARY KEY,action TEXT,ts TEXT)")
            db.execute("CREATE TABLE IF NOT EXISTS overview(key TEXT PRIMARY KEY, value TEXT)")
            db.execute("CREATE TABLE IF NOT EXISTS scan_items(pos INTEGER PRIMARY KEY, source TEXT, result TEXT)")
            db.execute("CREATE TABLE IF NOT EXISTS copies(id TEXT PRIMARY KEY,ts TEXT)")
            db.executemany("INSERT OR IGNORE INTO folders VALUES (?,?)", [(r,r) for r in ROLES])

            db.execute("CREATE TABLE IF NOT EXISTS inputs(name TEXT PRIMARY KEY)")
            current=db.execute("SELECT name FROM folders WHERE role='packages'").fetchone()[0]
            db.executemany("INSERT OR IGNORE INTO inputs VALUES(?)",[("packages",),(current.casefold(),)])
            db.execute("CREATE TABLE IF NOT EXISTS migrations(name TEXT PRIMARY KEY)")
            if not db.execute("SELECT 1 FROM migrations WHERE name='yandex-0.4.0'").fetchone():
                old=self.path/'drive.conf'
                if old.exists():
                    isolated=self.path/'legacy-google'
                    isolated.mkdir(mode=0o700,exist_ok=True)
                    os.chmod(isolated,0o700)
                    target=isolated/'drive.conf'
                    if target.exists():
                        raise DriveError('storage')
                    os.chmod(old,0o600)
                    os.replace(old,target)
                db.execute("DELETE FROM scan_items")
                db.execute("DELETE FROM overview WHERE key='catalog'")
                db.execute("INSERT INTO migrations VALUES('yandex-0.4.0')")

    def output_allowed(self,role,folder):
        with closing(sqlite3.connect(self.db)) as db:
            return (role in OUTPUTS and valid_name(folder)
                    and (folder.casefold() not in ROLES or folder.casefold()==role)
                    and not db.execute("SELECT 1 FROM inputs WHERE name=?",(folder.casefold(),)).fetchone())

    def folders(self, names=None):
        with closing(sqlite3.connect(self.db)) as db, db:
            if names is not None:
                if (not isinstance(names, dict) or set(names) != set(ROLES)
                        or not all(valid_name(n) for n in names.values())
                        or len({n.casefold() for n in names.values()}) != len(ROLES)):
                    raise ValueError("folders")
                if names["packages"].casefold() in OUTPUTS or not all(
                        self.output_allowed(r,names[r]) for r in OUTPUTS):
                    raise ValueError("folders")
                db.execute("INSERT OR IGNORE INTO inputs VALUES(?)",(names["packages"].casefold(),))
                db.executemany("UPDATE folders SET name=? WHERE role=?", [(names[r],r) for r in ROLES])
            return dict(db.execute("SELECT role,name FROM folders"))

    def settings(self, values=None):
        maxima = dict(storage=256,files=100,volume=20,events=10000,reports=500)
        with closing(sqlite3.connect(self.db)) as db, db:
            if values is not None:
                if not isinstance(values,dict) or set(maxima)!=set(values) or any(
                        type(v)!=int or not 1<=v<=maxima[k] for k,v in values.items()):
                    raise ValueError("settings")
                db.executemany("INSERT OR REPLACE INTO settings VALUES(?,?)",values.items())
            return {**maxima,"events":1000,"reports":100,**dict(db.execute("SELECT key,value FROM settings"))}

    def overview(self,key,value=None):
        with closing(sqlite3.connect(self.db)) as db,db:
            if value is not None:
                if key=="catalog":
                    db.execute("DELETE FROM scan_items")
                db.execute("INSERT OR REPLACE INTO overview VALUES(?,?)",(key,json.dumps(value)))
            row=db.execute("SELECT value FROM overview WHERE key=?",(key,)).fetchone()
            return json.loads(row[0]) if row else None

    def log(self, action, ok, *, ident="", project="", revision="", ms=0, result="", error="", report=""):
        ident = ident or uuid.uuid4().hex
        limits = self.settings()
        if re.search(r"(?i)secret|token|password|bearer|private.key|[a-z0-9_-]{30,}",project):
            project = "Скрыто"
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("INSERT INTO journal(ts,action,ok,id,project,revision,milliseconds,result,error) "
                       "VALUES(datetime('now'),?,?,?,?,?,?,?,?)",
                       (action,ok,ident,project,revision,ms,result,error))
            db.execute("DELETE FROM pending WHERE id=?",(ident,))
            for table,count in (("journal",limits["events"]),("reports",limits["reports"])):
                if table=="reports":
                    if not report:
                        continue
                    db.execute("INSERT INTO reports VALUES(?,datetime('now'),?,?)",(ident,action,report))
                db.execute(f"DELETE FROM {table} WHERE rowid NOT IN "
                           f"(SELECT rowid FROM {table} ORDER BY ts DESC,rowid DESC LIMIT ?)",(count,))

    def import_events(self,rows):
        # Only structured event codes from 0.2.0. Never persist free-form error messages.
        if not isinstance(rows,list) or len(rows)>100:
            raise ValueError()
        limit=self.settings()["events"]
        with closing(sqlite3.connect(self.db)) as db,db:
            db.execute("BEGIN IMMEDIATE")
            imported=0
            for row in reversed(rows):
                stamp,action,ok=row
                if action not in ("diag","verify","compare") or type(ok)!=bool:
                    raise ValueError()
                dt=datetime.strptime(stamp,"%Y-%m-%dT%H:%M:%S.%fZ")
                ident=uuid.uuid5(uuid.NAMESPACE_URL,f"ha-deploy/0.2.0/{stamp}/{action}/{ok}").hex
                imported+=db.execute(
                    "INSERT INTO journal(ts,action,ok,id,result,error) SELECT ?,?,?,?,?,? "
                    "WHERE NOT EXISTS (SELECT 1 FROM journal WHERE id=?)",
                    (dt.strftime("%Y-%m-%d %H:%M:%S"),action,ok,ident,"Импорт 0.2.0",
                     "" if ok else "Ошибка проверки 0.2.0",ident)).rowcount
            db.execute("DELETE FROM journal WHERE rowid NOT IN "
                       "(SELECT rowid FROM journal ORDER BY ts DESC,rowid DESC LIMIT ?)",(limit,))
        return {"imported":imported}

    def records(self,p):
        with closing(sqlite3.connect(self.db)) as db:
            db.row_factory=sqlite3.Row
            query="SELECT * FROM journal WHERE 1"
            args=[]
            for key,expr in (("date","substr(ts,1,10)"),("type","action"),("status","ok")):
                if p.get(key,"")!="":
                    query+=" AND "+expr+"=?"
                    args.append(p[key])
            return [dict(r) for r in db.execute(query+" ORDER BY ts DESC,rowid DESC",args)]

    def journal(self, action=None, ok=True, clear=False, detail="", ms=0):
        if action is not None:
            if action not in EVENTS + ACTIONS or type(ok) is not bool or type(ms)!=int:
                raise ValueError("event")
            if detail and not re.fullmatch(r"[a-z0-9_=, -]{1,120}",detail):
                raise ValueError("detail")
            self.log(action,ok,ms=max(0,min(ms,3600000)),result=detail or ("Выполнено" if ok else "Отклонено"),
                     error="" if ok else "Ошибка проверки в браузере")
        with closing(sqlite3.connect(self.db)) as db, db:
            if clear:
                db.execute("DELETE FROM journal")
            return db.execute("SELECT ts,action,ok FROM journal ORDER BY ts DESC,rowid DESC LIMIT 100").fetchall()

    def connect(self, token, client_id=None, client_secret=None):
        if not isinstance(token, dict) or not all(
            isinstance(token.get(k), str) and 0 < len(token[k]) <= 8192
            for k in ("access_token", "refresh_token")
        ):
            raise ValueError("oauth")
        if (not isinstance(client_id,str) or not re.fullmatch(r'[a-fA-F0-9]{32}',client_id)
                or not isinstance(client_secret,str) or not re.fullmatch(r'[A-Za-z0-9_-]{16,256}',client_secret)
                or any(c in token[k] for k in ('access_token','refresh_token') for c in '\r\n\x00')
                or type(token.get('expires_in')) is not int or not 1<=token['expires_in']<=10**10):
            raise ValueError('oauth')
        from datetime import timedelta
        clean = {k:token[k] for k in ("access_token", "refresh_token")}
        clean['expiry']=(datetime.now(timezone.utc)+timedelta(seconds=token['expires_in'])).isoformat()
        clean["token_type"] = "OAuth"
        tmp = self.path / "pending.conf"
        try:
            with open(tmp,'w',encoding='utf-8',opener=lambda p,f:os.open(p,f,0o600)) as stream:
                os.chmod(tmp,0o600)
                stream.write('[deploy]\ntype = yandex\napp_folder = true\nclient_id = '+client_id+
                             '\nclient_secret = '+client_secret+'\ntoken = '+json.dumps(clean)+'\n')
                stream.flush()
                os.fsync(stream.fileno())
            self.run("lsjson", "deploy:", "--dirs-only", "--max-depth", "1", config=tmp)
            self.run('mkdir','deploy:'+ROOT,config=tmp)
            for role in OUTPUTS:
                self.run('mkdir','deploy:'+ROOT+'/'+self.folders()[role],config=tmp)
            os.replace(tmp, self.config)
        finally:
            tmp.unlink(missing_ok=True)

    def remaining(self):
        remaining = getattr(self.execution,"deadline",float("inf"))-time.monotonic()
        if remaining<=0:
            raise TimeoutError()
        return min(remaining,120)

    def run(self, *args, config=None, data=None, output=None):
        for attempt in range(3):
            try:
                return self._run(*args,config=config,data=data,output=output)
            except DriveError as e:
                if str(e)!="network" or attempt==2 or args[0] not in ("lsjson","cat"):
                    raise
                if output:
                    output.seek(0)
                    output.truncate()
                time.sleep(0.25*(2**attempt))

    def _run(self, *args, config=None, data=None, output=None):
        profile = config or self.config
        if not profile.exists():
            raise DriveError("disconnected")
        self.refresh(profile)
        cmd = ["rclone", "--config", str(profile), "--yandex-app-folder",
               "--retries", "1", "--low-level-retries", "2", *args]
        try:
            proc = subprocess.run(cmd, input=data, timeout=self.remaining(), check=True,
                                  stdout=output or subprocess.PIPE, stderr=subprocess.PIPE,
                                  env={"HOME":str(self.path), "PATH":"/usr/bin:/bin"})
        except subprocess.CalledProcessError as error:
            message = (error.stderr or b"").lower()
            for reason, markers in (
                ("auth", (b"invalid_grant", b"refresh token", b"401", b"expired", b"unauthorized")),
                ("denied", (b"403", b"permission", b"not found", b"404")),
                ("network", (b"429",b"500",b"502",b"503",b"504",b"timeout", b"dial tcp", b"connection", b"no such host")),
            ):
                if any(marker in message for marker in markers):
                    raise DriveError(reason) from None
            raise DriveError("cloud") from None
        except subprocess.TimeoutExpired:
            raise DriveError("network") from None
        except FileNotFoundError:
            raise DriveError("rclone") from None
        return proc.stdout

    def refresh(self, profile):
        """Refresh atomically, retaining the previous profile on every failure."""
        from oauth import exchange, OAuthError
        from datetime import timedelta
        with self.profile_lock:
            try:
                parser=configparser.ConfigParser(interpolation=None)
                parser.read(profile,encoding='utf-8')
                section=parser['deploy']
                if section.get('type')!='yandex' or section.get('app_folder')!='true':
                    raise DriveError('auth')
                token=json.loads(section['token'])
                expiry=datetime.fromisoformat(token['expiry'].replace('Z','+00:00'))
                if expiry>datetime.now(timezone.utc)+timedelta(seconds=60):
                    return
                fresh=exchange(dict(grant_type='refresh_token',client_id=section['client_id'],
                    client_secret=section['client_secret'],refresh_token=token['refresh_token']))
                if (not isinstance(fresh.get('access_token'),str) or not fresh['access_token']
                        or type(fresh.get('expires_in')) is not int or not 1<=fresh['expires_in']<=10**10):
                    raise DriveError('auth')
                token.update(access_token=fresh['access_token'],token_type='OAuth',
                    refresh_token=fresh.get('refresh_token') or token['refresh_token'],
                    expiry=(datetime.now(timezone.utc)+timedelta(seconds=fresh['expires_in'])).isoformat())
                section['token']=json.dumps(token)
                descriptor,name=tempfile.mkstemp(prefix='refresh-',suffix='.conf',dir=self.path)
                try:
                    with os.fdopen(descriptor,'w',encoding='utf-8') as stream:
                        parser.write(stream)
                        stream.flush()
                        os.fsync(stream.fileno())
                    os.replace(name,profile)
                finally:
                    Path(name).unlink(missing_ok=True)
            except OAuthError as exc:
                raise DriveError(str(exc)) from None
            except (ValueError,KeyError,TypeError,configparser.Error):
                raise DriveError('auth') from None

    def health(self):
        rows = json.loads(self.run("lsjson","deploy:"+ROOT,"--dirs-only","--max-depth","1"))
        names = [row["Name"] for row in rows]
        if names.count(self.folders()["packages"]) != 1:
            raise DriveError("folder")
        return self.execute("list","packages",catalog=True)

    def execute(self, action, role, name="", data=b"", catalog=False):
        folders = self.folders()
        if action == "init":
            if not all(self.output_allowed(r,folders[r]) for r in OUTPUTS):
                raise ValueError("folders")
            for r in OUTPUTS:
                self.run("mkdir","deploy:"+ROOT+"/"+folders[r])
            return {}
        base = "deploy:"+ROOT+"/"+folders[role]
        if action in ("write","zip"):
            if ((action,role) not in (("write","reports"),("zip","archive"),("zip","backups"))
                    or not self.output_allowed(role,folders[role])):
                raise ValueError("destination")
            if not 0 < len(data) <= MAX:
                raise ValueError("size")
            suffix = ".zip" if action=="zip" else ".txt"
            filename = datetime.now(timezone.utc).strftime("ha-deploy-%Y%m%d-%H%M%S-")+uuid.uuid4().hex+suffix
            self.run("mkdir",base)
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
        return self.read_known(role,matches[0])

    def read_known(self,role,row):
        # Only called with a server-side snapshot or a fresh unique listing.
        name=row["name"]
        if not valid_name(name) or not 0<=row["size"]<=MAX:
            raise ValueError("file")
        base="deploy:"+ROOT+"/"+self.folders()[role]
        with tempfile.TemporaryFile(dir=self.path) as out:
            self.run("cat", base+"/"+name, "--count", str(MAX+1), output=out)
            out.seek(0)
            raw = out.read(MAX+1)
        if len(raw) != row["size"]:
            raise ValueError("size")
        return raw
