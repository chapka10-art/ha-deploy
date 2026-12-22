import json
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

from jobs import Jobs, VERSION, ERRORS, reason, now
from packages import digest, Invalid, build, compare, legacy, require, verify
from reviews import COMMANDS, Reviews
from storage import DriveError

BACKGROUND=(COMMANDS-{"history"}) | {"connect","disconnect","init","list","read",
    "diagnose","sendReport","createCopy","verifyCopy","compareCopies","restoreCopy",
    "downloadCopy","uploadCopy","scan","foldersSave","limitsSave"}


class Operations:
    def __init__(self,store):
        self.store=store
        self.reviews=Reviews(store)
        self.jobs=Jobs(store,self.dispatch)

    def reports(self,key=None):
        with closing(sqlite3.connect(self.store.db)) as db:
            if key is not None:
                row=db.execute("SELECT body FROM reports WHERE id=?",(key,)).fetchone()
                require(row,"unknown")
                return {"id":key,"body":row[0]}
            return {"items":[dict(id=i,ts=t,action=a) for i,t,a in db.execute(
                "SELECT id,ts,action FROM reports ORDER BY rowid DESC")]}

    def copies(self):
        with closing(sqlite3.connect(self.store.db)) as db:
            return {"items":[dict(id=i,ts=t,project=p,version=v) for i,t,p,v in db.execute(
                "SELECT id,ts,project,revision FROM copies JOIN packages USING(id) ORDER BY copies.rowid DESC")]}

    def remember(self,key):
        with closing(sqlite3.connect(self.store.db)) as db,db:
            db.execute("INSERT OR IGNORE INTO copies VALUES(?,datetime('now'))",(key,))

    def copy(self,key):
        with closing(sqlite3.connect(self.store.db)) as db:
            require(db.execute("SELECT 1 FROM copies WHERE id=?",(key,)).fetchone(),"unknown")
        return self.reviews.load(key,True)

    def diagnose(self,p,progress):
        checks=[]
        faults=0
        def add(label,value,ok=True):
            nonlocal faults
            checks.append(label+": "+str(value))
            faults+=int(not ok)
        index=Path(__file__).with_name("index.html").read_text(encoding="utf-8")
        add("Версия интерфейса и сервера",VERSION if "HA Deploy "+VERSION in index else "расхождение",
            "HA Deploy "+VERSION in index)
        add("Сервер","доступен")
        add("SHA-256","доступен на сервере")
        with closing(sqlite3.connect(self.store.db)) as db,db:
            valid=db.execute("PRAGMA quick_check").fetchone()[0]=="ok"
            db.execute("CREATE TABLE IF NOT EXISTS diagnostics(ts TEXT)")
            db.execute("DELETE FROM diagnostics")
            db.execute("INSERT INTO diagnostics VALUES(datetime('now'))")
        add("SQLite","доступна" if valid else "ошибка",valid)
        space=shutil.disk_usage(self.store.path).free//1024**2
        add("Свободно",f"{space} МиБ",space>=32)
        add("Очередь и выполняемые задачи",len(self.jobs.snapshot()))
        add("Профиль Диск","сохранён" if self.store.config.exists() else "не подключён")
        progress(15)
        try:
            folders=json.loads(self.store.run("lsjson","deploy:HA-Deploy","--dirs-only","--max-depth","1"))
            names=[r["Name"] for r in folders]
            add("Яндекс Диск, авторизация и корень","доступны")
            for role,name in self.store.folders().items():
                try:
                    if names.count(name)!=1:
                        raise DriveError("folder")
                    self.store.execute("list",role)
                    add("Чтение "+role,"доступно")
                except Exception as exc:
                    add("Чтение "+role,ERRORS[reason(exc)],False)
        except Exception as exc:
            add("Диск, авторизация и чтение каталогов",ERRORS[reason(exc)],False)
        progress(50)
        if p.get("write") is True:
            try:
                self.reviews.call("testwrite",{},b"")
                add("Запись в reports","тестовый отчёт записан")
            except Exception as exc:
                add("Запись в reports",ERRORS[reason(exc)],False)
        else:
            add("Запись в reports","пропущена без подтверждения")
        items=self.reviews.history()
        bad=0
        for n,r in enumerate(items):
            progress(55+int(35*n/len(items)))
            try:
                self.reviews.load(r["id"],True)
            except Invalid:
                bad+=1
        add("Пакеты и копии",f"проверено {len(items)}, повреждено {bad}",bad==0)
        errors=self.store.records({"status":"0"})
        add("Ошибок в журнале",len(errors))
        for r in errors[:5]:
            add(r["ts"]+" UTC",r["error"] if r["error"] in ERRORS.values() else "Ошибка операции")
        return dict(checks="\n".join(checks),faults=faults)

    def partial(self):
        with closing(sqlite3.connect(self.store.db)) as db:
            total=db.execute("SELECT COUNT(*) FROM scan_items").fetchone()[0]
            done=[json.loads(r[0]) for r in db.execute(
                "SELECT result FROM scan_items WHERE result IS NOT NULL ORDER BY pos")]
        return dict(total=total,done=len(done),items=done)

    def scan(self,progress):
        # A session survives timeouts and process restarts. Keep the last complete
        # overview until all entries in the new snapshot have been processed.
        with closing(sqlite3.connect(self.store.db)) as db:
            total=db.execute("SELECT COUNT(*) FROM scan_items").fetchone()[0]
            if not total:
                files=self.reviews.call("health",{},b"")["files"]
                total=len(files)
                with db:
                    db.executemany("INSERT INTO scan_items(pos,source) VALUES(?,?)",
                                   ((i,json.dumps(row)) for i,row in enumerate(files)))
            pending=db.execute("SELECT pos,source FROM scan_items WHERE result IS NULL "
                               "ORDER BY pos LIMIT 12").fetchall()
            batch=[]
            done=total
            for pos,source in pending:
                progress(15+int(pos*75/total))
                row=json.loads(source)
                item={"name":row["name"]}
                if row.get("issue"):
                    item["issue"]=row["issue"]
                else:
                    try:
                        data=self.store.read_known("packages",row)
                        manifest,_=verify(data)
                        item.update(id=digest(data),project=manifest["project"],
                                    version=manifest["version"],date=manifest["date"])
                    except Invalid as exc:
                        item["issue"]=reason(exc)
                    except ValueError:
                        item["issue"]="stale"
                    except DriveError as exc:
                        if str(exc)!="denied":
                            raise
                        item["issue"]="denied"
                with db:
                    db.execute("UPDATE scan_items SET result=? WHERE pos=?",(json.dumps(item),pos))
                batch.append(item)
                done=pos+1
                if self.store.remaining()<30:
                    break
        if done==total:
            catalog=self.partial()["items"]
            self.store.overview("catalog",catalog)
            return dict(catalog=catalog,complete=True,done=done,total=total)
        return dict(catalog=batch,complete=False,done=done,total=total)

    def dispatch(self,action,p,raw,progress):
        s=self.store
        progress(10)
        if action=="scan":
            return self.scan(progress)
        if action=="diagnose":
            return self.diagnose(p,progress)
        if action=="sendReport":
            return s.execute("write","reports",data=self.reports(p["id"])["body"].encode())
        if action=="createCopy":
            if raw.startswith(b"PK"):
                data=raw
            else:
                obj=json.loads(raw)
                files=legacy(raw)
                progress(40)
                data=build(obj["project"],obj["version"],now()[:10],"Резервная копия "+now(),files)
            m,_=verify(data)
            progress(75)
            key=self.reviews.save(data,m["project"],m["version"],"backup")
            self.remember(key)
            return {"id":key,"manifest":m}
        if action in ("verifyCopy","compareCopies","downloadCopy","restoreCopy","uploadCopy"):
            data,m,files=self.copy(p["id"])
            progress(60)
            if action=="uploadCopy":
                return s.execute("zip","backups",data=data)
            if action in ("downloadCopy","restoreCopy"):
                return data
            if action=="compareCopies":
                rows=compare(self.copy(p["base"])[2],files)
                return dict(rows=rows,manifest=m,counts={k:sum(r["status"]==k for r in rows)
                    for k in ("added","removed","changed","same")})
            return {"manifest":m}
        if action in COMMANDS:
            if action=="publish" and p.get("role")=="backups":
                self.reviews.load(p["id"])
                self.remember(p["id"])
            result=self.reviews.call(action,p,raw)
            if action in ("review","select","reopen"):
                m=result["manifest"]
                s.overview("last",m["project"]+" "+m["version"])
            return result
        if action=="connect":
            client_id,client_secret,token=s.oauth.finish(p["session"],p["code"])
            s.connect(token,client_id,client_secret)
            s.overview("catalog",[])
        elif action=="disconnect":
            s.oauth.clear()
            s.config.unlink(missing_ok=True)
            s.overview("catalog",[])
        elif action=="foldersSave":
            folders=s.folders(p["folders"])
            s.overview("catalog",[])
            return {"folders":folders}
        elif action=="limitsSave":
            return {"limits":s.settings(p["limits"])}
        elif action in ("list","read","init"):
            return s.execute(action,p.get("role"),p.get("name"),raw)
        else:
            raise ValueError()
        return {}
