"""Only server-verified ZIPs can become installable artifacts."""
import sqlite3
from contextlib import closing
from packages import digest, verify, compare, lines, version, legacy, require, ZIP_LIMIT
from storage import valid_name
from collections import Counter

COMMANDS = {"health","testwrite","reference","probe","select","review","history",
            "retrieve","publish","detail","picture","reopen"}


class Reviews:
    def __init__(self,store):
        self.store = store
        with closing(sqlite3.connect(store.db)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS packages "
                       "(id TEXT PRIMARY KEY,project TEXT,revision TEXT,kind TEXT,raw BLOB)")

    def history(self):
        with closing(sqlite3.connect(self.store.db)) as db:
            return [dict(id=i,project=p,version=v,kind=k) for i,p,v,k in db.execute(
                "SELECT id,project,revision,kind FROM packages ORDER BY rowid DESC")]

    def save(self,raw,project,revision,kind):
        limits = self.store.settings()
        if kind!="legacy":
            manifest,_ = verify(raw)
            require(len(manifest["files"])<=limits["files"] and sum(f["size"] for f in manifest["files"])<=limits["volume"]*1024**2,"limits")
        key = digest(raw)
        with closing(sqlite3.connect(self.store.db)) as db, db:
            if not db.execute("SELECT 1 FROM packages WHERE id=?",(key,)).fetchone():
                used = db.execute("SELECT COALESCE(SUM(length(raw)),0) FROM packages").fetchone()[0]
                require(used+len(raw)<=limits["storage"]*1024**2,"capacity")
                db.execute("INSERT INTO packages VALUES(?,?,?,?,?)",(key,project,revision,kind,raw))
            elif kind=="package":
                db.execute("UPDATE packages SET kind=? WHERE id=?",(kind,key))
        return key

    def load(self,key,reference=False):
        with closing(sqlite3.connect(self.store.db)) as db:
            row = db.execute("SELECT kind,raw FROM packages WHERE id=?",(key,)).fetchone()
        require(row and digest(row[1])==key, "unknown")
        kind,raw = row
        if reference and kind=="legacy":
            return raw,None,legacy(raw)
        require(reference or kind=="package","unknown")
        manifest,files = verify(raw)
        return raw,manifest,files

    def process(self,raw,base="",remember=True):
        m,files = verify(raw)
        project = m["project"]
        previous = [r for r in self.history() if r["kind"]=="package" and r["project"]==project]
        latest = max(previous,key=lambda r:version(r["version"]),default=None)
        candidate = digest(raw)
        if base=="auto":
            older = (r for r in previous if version(r["version"]) < version(m["version"]))
            predecessor = max(older,key=lambda r:version(r["version"]),default=None)
            base = predecessor["id"] if predecessor else ""
        old = {}
        if base:
            _,ref,old = self.load(base,True)
            require(not ref or ref["project"]==project,"project")
        rows = compare(old,files)
        counts = {k:sum(r["status"]==k for r in rows) for k in ("added","changed","removed","same")}
        relation = "first"
        if latest:
            x,y = version(m["version"]),version(latest["version"])
            relation = ("newer" if x>y else "older" if x<y else
                        "current" if latest["id"]==digest(raw) else "conflict")
        key = self.save(raw,project,m["version"],"package") if remember else digest(raw)
        return dict(id=key,manifest=m,base=base,rows=rows,counts=counts,relation=relation,
                    previous=latest["version"] if latest else None)

    def call(self,action,p,raw):
        if action=="history":
            return {"items":self.history()}
        if action=="health":
            catalog = self.store.health()
            names = Counter(r["name"] for r in catalog["files"])
            for row in catalog["files"]:
                if not valid_name(row["name"]):
                    row["issue"]="name"
                elif names[row["name"]]>1:
                    row["issue"]="duplicate"
                elif not 0 < row["size"] <= ZIP_LIMIT:
                    row["issue"]="size"
            catalog["rejected"]=sum("issue" in r for r in catalog["files"])
            return catalog
        if action=="testwrite":
            return self.store.execute("write","reports",data=b"HA Deploy 0.4.0 - Yandex Disk write test\n")
        if action=="reference":
            if raw.startswith(b"PK"):
                m,_ = verify(raw)
                key = self.save(raw,m["project"],m["version"],"reference")
            else:
                legacy(raw)
                key = self.save(raw,"JSON","ha_deploy/1","legacy")
            return {"id":key}
        if action=="review":
            return self.process(raw,p["base"])
        if action in ("probe","select"):
            data = self.store.execute("read","packages",p["name"])
            m,_ = verify(data)
            if action=="probe":
                return dict(id=digest(data),project=m["project"],version=m["version"],date=m["date"])
            require(digest(data)==p["id"],"stale")
            return self.process(data,p["base"])
        data,m,files = self.load(p["id"])
        if action=="reopen":
            return self.process(data,p["base"],False)
        if action=="retrieve":
            return data
        if action=="publish":
            require(p["role"] in ("archive","backups"),"folder")
            return self.store.execute("zip",p["role"],data=data)
        old = {}
        if p.get("base"):
            _,ref,old = self.load(p["base"],True)
            require(not ref or ref["project"]==m["project"],"project")
        path = p["path"]
        require(path in old or path in files,"path")
        if action=="picture":
            return (old if p["side"]=="before" else files)[path]
        return lines(old.get(path,b""),files.get(path,b""),p.get("cursor"))
