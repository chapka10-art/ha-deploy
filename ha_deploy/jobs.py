"""One worker serializes Drive profile use. HTTP requests never wait for rclone."""
import hashlib
import json
import queue
import sqlite3
from contextlib import closing
import threading
import time
import uuid
from datetime import datetime, timezone

from packages import Invalid
from storage import DriveError

VERSION = "0.3.0"
ERRORS = {
    "cursor":"Недопустимая позиция страницы",
    "auth":"Повторите авторизацию Google Drive", "network":"Сеть недоступна",
    "denied":"Доступ запрещён или папка недоступна", "timeout":"Истекло время операции",
    "disconnected":"Drive не подключён", "rclone":"rclone недоступен",
    "capacity":"Нет места в хранилище пакетов", "limits":"Превышены ограничения пакета",
    "invalid":"Некорректные параметры", "checksum":"Не совпадает SHA-256",
    "structure":"Повреждён ZIP", "manifest":"Некорректный манифест",
    "unknown":"Объект не найден", "folder":"Папка недоступна", "internal":"Внутренняя ошибка",
    "stale":"Файл изменился", "project":"Другой проект", "size":"Ошибка размера",
    "cloud":"Ошибка Google Drive", "storage":"Ошибка сохранения результата",
    "duplicate":"Дубликат", "count":"Недопустимое число файлов", "path":"Недопустимый путь",
    "special":"Ссылка или специальный файл", "extra":"Лишний файл", "missing":"Файл отсутствует",
    "version":"Некорректная версия", "extension":"Недопустимый тип", "ratio":"Опасное сжатие"
}


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def reason(exc):
    if isinstance(exc,TimeoutError):
        return "timeout"
    if isinstance(exc,(Invalid,DriveError)):
        return str(exc) if str(exc) in ERRORS else "invalid"
    return "invalid" if isinstance(exc,(ValueError,TypeError,KeyError)) else "internal"


class Jobs:
    def __init__(self,store,dispatch,timeout=300):
        self.store,self.dispatch,self.timeout=store,dispatch,timeout
        self.lock=threading.Lock()
        self.pending=queue.Queue()
        self.active={}
        self.finished={}
        self.closing=False
        with closing(sqlite3.connect(store.db)) as db:
            interrupted=db.execute("SELECT id,action,ts FROM pending").fetchall()
        for ident,action,ts in interrupted:
            message="Сервер остановлен. Проверьте результат перед повтором."
            store.log(action,False,ident=ident,result="Прервано",error=message,
                      report=f"HA Deploy {VERSION} · {now()}\n{action} · {ident} · {ts} UTC\n{message}")
        self.worker=threading.Thread(target=self.loop,daemon=True)
        self.worker.start()

    def close(self):
        with self.lock:
            if not self.closing:
                self.closing=True
                self.pending.put(None)
        self.worker.join()

    def clean(self):
        while self.finished and (len(self.finished)>40 or
                next(iter(self.finished.values()))[0]<time.monotonic()-300 or
                sum(len(x[2]) for x in self.finished.values() if isinstance(x[2],bytes))>64*1024**2):
            del self.finished[next(iter(self.finished))]

    def submit(self,action,p,raw):
        key=hashlib.sha256(json.dumps([action,p],sort_keys=True).encode())
        key.update(raw)
        fingerprint=key.digest()
        with self.lock:
            self.clean()
            for ident,job in self.active.items():
                if job["key"]==fingerprint:
                    return ident
            if (self.closing or len(self.active)>=12 or
                    sum(j["bytes"] for j in self.active.values())+len(raw)>60*1024**2):
                raise queue.Full()
            ident=uuid.uuid4().hex
            with closing(sqlite3.connect(self.store.db)) as db,db:
                db.execute("INSERT INTO pending VALUES(?,?,datetime('now'))",(ident,action))
            self.active[ident]=dict(key=fingerprint,bytes=len(raw),action=action,progress=0,status="queued")
            self.pending.put((ident,action,p,raw))
            return ident

    def snapshot(self):
        with self.lock:
            return [dict(id=i,action=j["action"],progress=j["progress"],status=j["status"])
                    for i,j in self.active.items()]

    def poll(self,ident):
        with self.lock:
            self.clean()
            if ident in self.active:
                return 202,dict(job=ident,progress=self.active[ident]["progress"])
            if ident not in self.finished:
                return 404,{"error":"unknown"}
            return self.finished[ident][1:]

    def loop(self):
        while True:
            task=self.pending.get()
            if task is None:
                return
            try:
                self.perform(*task)
            except Exception:
                with self.lock:
                    self.active.pop(task[0],None)
                    self.finished[task[0]]=(time.monotonic(),500,{"error":"storage"})
            finally:
                del task

    def perform(self,ident,action,p,raw):
        started=time.monotonic()
        self.store.execution.deadline=started+self.timeout
        def progress(value):
            self.store.remaining()
            with self.lock:
                self.active[ident].update(status="running",progress=value)
        project=revision=error=""
        result="Выполнено"
        extra=""
        try:
            progress(5)
            data=self.dispatch(action,p,raw,progress)
            progress(95)
            info=data if isinstance(data,dict) else {}
            meta=info.get("manifest",info)
            project=meta.get("project","")
            revision=meta.get("version","")
            if not project and p.get("id"):
                project,revision=self.metadata(p["id"])
            if info.get("counts"):
                result=", ".join(f"{k}={v}" for k,v in info["counts"].items())
            elif "files" in info:
                result="Файлов: "+str(len(info["files"]))
            elif "catalog" in info:
                result="Пакетов: "+str(len(info["catalog"]))
            if action=="scan":
                rejected=sum("issue" in r for r in info["catalog"])
                result+=f", отклонено: {rejected}"
            if action=="diagnose":
                extra=info["checks"]
                if info["faults"]:
                    error="Обнаружены проблемы: "+str(info["faults"])
                    result="Проверка завершена с замечаниями"
            code=200
        except Exception as exc:
            key=reason(exc)
            error=ERRORS[key]
            result="Не выполнено"
            data={"error":key}
            code=422 if isinstance(exc,Invalid) else 502 if isinstance(exc,DriveError) else 400
        duration=round(1000*(time.monotonic()-started))
        text=(f"HA Deploy {VERSION} · {now()}\nОперация {action} · {ident}\n"
              f"Длительность {duration} мс\n{result}\nОшибка: {error or 'нет'}\n{extra}")
        self.store.log(action,not error,ident=ident,project=project,revision=revision,
                       ms=duration,result=result,error=error,report=text)
        if action=="diagnose" and code==200:
            data={"id":ident,"body":text}
        with self.lock:
            del self.active[ident]
            self.finished[ident]=(time.monotonic(),code,data)
            self.clean()

    def metadata(self,key):
        with closing(sqlite3.connect(self.store.db)) as db:
            return db.execute("SELECT project,revision FROM packages WHERE id=?",(key,)).fetchone() or ("","")
