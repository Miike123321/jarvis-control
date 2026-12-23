"""Private revision-scoped local project checklist. No external system writes."""
from contextlib import closing
from pathlib import Path
import os
import json
import re
import sqlite3
import stat
import time
import uuid

FEATURE_CONFIG = "project-features.json"
PROJECT_ID = re.compile(r"^[A-Za-z0-9_-]{1,80}$")
TZ = frozenset({"todo", "writing", "review", "approved"})
IMPL = frozenset({"todo", "in_progress", "blocked", "done"})
TEXT_LIMITS = {"text": 1200, "owner_comment": 2000, "acceptance": 2000, "assignee": 150, "source": 1200, "group": 160}
FIELDS = frozenset(TEXT_LIMITS) | {"tz_status", "implementation_status"}
DEFAULTS = {"owner_comment": "", "acceptance": "", "assignee": "", "source": "", "group": "", "tz_status": "todo",
            "implementation_status": "todo"}
MAX_ITEMS = 200
MAX_SEED = 40


class Conflict(ValueError):
    """Review latest local revision before retrying a mutation."""


def project_id(value):
    if not isinstance(value, str) or not PROJECT_ID.fullmatch(value):
        raise ValueError("Неверный проект.")
    return value


def feature_flags(root, pid):
    """Owner-controlled private allowlist. Missing or insecure file means disabled."""
    pid=project_id(pid);root=Path(root);p=root/FEATURE_CONFIG
    try:
        r=root.lstat();f=p.lstat()
        if root.is_symlink() or not stat.S_ISDIR(r.st_mode) or r.st_uid!=os.getuid() or r.st_mode&0o077:
            return {}
        if p.is_symlink() or not stat.S_ISREG(f.st_mode) or f.st_uid!=os.getuid() or f.st_mode&0o077 or f.st_size>65536:
            return {}
        data=json.loads(p.read_text(encoding="utf-8"));projects=data.get("projects",{}) if isinstance(data,dict) else {}
        feature=projects.get(pid) if isinstance(projects,dict) else None
        return {k:True for k in ("checklist","designs","source_review") if isinstance(feature,dict) and feature.get(k) is True}
    except (OSError,ValueError,TypeError):
        return {}

def enabled(root,pid):return feature_flags(root,pid).get("checklist") is True


def fields(raw, *, required=False):
    if not isinstance(raw, dict) or not raw or set(raw) - FIELDS:
        raise ValueError("Неверные поля пункта.")
    out = {}
    for k, v in raw.items():
        if k in TEXT_LIMITS:
            if not isinstance(v, str) or len(v.strip()) > TEXT_LIMITS[k] or (k == "text" and not v.strip()):
                raise ValueError("Введите допустимый текст пункта.")
            out[k] = v.strip()
        elif k == "tz_status":
            if not isinstance(v, str) or v not in TZ:
                raise ValueError("Неверный статус ТЗ.")
            out[k] = v
        else:
            if not isinstance(v, str) or v not in IMPL:
                raise ValueError("Неверный статус реализации.")
            out[k] = v
    if required and "text" not in out:
        raise ValueError("Введите текст пункта.")
    return out


def key(raw):
    if not isinstance(raw, str) or len(raw) != 32 or any(c not in "0123456789abcdef" for c in raw):
        raise ValueError("Неверный идентификатор пункта.")
    return raw


class Store:
    def __init__(self, root):
        self.root = Path(root)
        self.path = self.root / "project-checklist.sqlite"

    def require(self,pid):
        pid=project_id(pid)
        if not enabled(self.root,pid):raise ValueError("Чек-лист не открыт для этого проекта.")
        return pid

    def db(self):
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        s = self.root.lstat()
        if self.root.is_symlink() or not stat.S_ISDIR(s.st_mode) or s.st_uid != os.getuid() or s.st_mode & 0o077:
            raise PermissionError("Private checklist directory required")
        fd = os.open(self.path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        try:
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid() or st.st_mode & 0o077:
                raise PermissionError("Private checklist database required")
        finally:
            os.close(fd)
        c = sqlite3.connect(self.path, isolation_level=None, timeout=5)
        c.row_factory = sqlite3.Row
        try:
            c.execute("CREATE TABLE IF NOT EXISTS revisions(project_id TEXT PRIMARY KEY, revision INTEGER NOT NULL)")
            c.execute("""CREATE TABLE IF NOT EXISTS checklist_items(
                id TEXT PRIMARY KEY, project_id TEXT NOT NULL, position INTEGER NOT NULL,
                text TEXT NOT NULL, owner_comment TEXT NOT NULL, acceptance TEXT NOT NULL, assignee TEXT NOT NULL,
                source TEXT NOT NULL, "group" TEXT NOT NULL,
                tz_status TEXT NOT NULL CHECK(tz_status IN ('todo','writing','review','approved')),
                implementation_status TEXT NOT NULL CHECK(implementation_status IN ('todo','in_progress','blocked','done')),
                archived INTEGER NOT NULL DEFAULT 0, created REAL NOT NULL, updated REAL NOT NULL)""")
            c.execute("CREATE INDEX IF NOT EXISTS checklist_project_order ON checklist_items(project_id,archived,position)")
        except BaseException:
            c.close()
            raise
        return c

    @staticmethod
    def _revision(c, pid):
        row = c.execute("SELECT revision FROM revisions WHERE project_id=?", (pid,)).fetchone()
        return row["revision"] if row else 0

    @staticmethod
    def _view(c, pid):
        rows = c.execute("""SELECT id, text, owner_comment, acceptance, assignee, source, "group", tz_status, implementation_status,
          archived, position, created, updated FROM checklist_items WHERE project_id=?
          ORDER BY archived,position,id LIMIT ?""", (pid, MAX_ITEMS)).fetchall()
        return {"project_id": pid, "revision": Store._revision(c, pid),
                "items": [dict(r, archived=bool(r["archived"])) for r in rows]}

    def view(self, pid):
        pid = self.require(pid)
        with closing(self.db()) as c:
            c.execute("BEGIN")
            result = self._view(c, pid)
            c.execute("COMMIT")
            return result

    @staticmethod
    def _append(c, pid, vals):
        n = c.execute("SELECT COUNT(*) FROM checklist_items WHERE project_id=?", (pid,)).fetchone()[0]
        if n >= MAX_ITEMS:
            raise ValueError("Достигнут лимит пунктов, включая архив.")
        pos = c.execute("SELECT COALESCE(MAX(position),0)+1 FROM checklist_items WHERE project_id=?",(pid,)).fetchone()[0]
        data=DEFAULTS | vals
        now=time.time()
        c.execute("""INSERT INTO checklist_items(id,project_id,position,text,owner_comment,acceptance,assignee,source,"group",
                   tz_status,implementation_status,archived,created,updated) VALUES(?,?,?,?,?,?,?,?,?,?,?,0,?,?)""",
                  (uuid.uuid4().hex,pid,pos,data["text"],data["owner_comment"],data["acceptance"],data["assignee"],
                   data["source"],data["group"],data["tz_status"],data["implementation_status"],now,now))

    def apply(self, data):
        if not isinstance(data, dict):
            raise ValueError("Неверное действие.")
        pid = self.require(data.get("project_id"))
        revision = data.get("revision")
        if type(revision) is not int or not 0 <= revision < 2**53:
            raise ValueError("Укажите редакцию чек-листа.")
        action = data.get("action")
        extras = {"seed": {"items"}, "add": {"fields"}, "update": {"id", "fields"},
                  "move": {"id","direction"}, "archive": {"id"}, "restore": {"id"}}
        if not isinstance(action, str) or action not in extras or set(data) != {"project_id","revision","action"} | extras[action]:
            raise ValueError("Неизвестное действие или параметры.")
        val=None
        if action == "seed":
            raw=data["items"]
            if not isinstance(raw,list) or not 1 <= len(raw) <= MAX_SEED:
                raise ValueError("Укажите от 1 до 40 явно выбранных пунктов.")
            val=[fields(x,required=True) for x in raw]
        elif action == "add": val=fields(data["fields"],required=True)
        elif action == "update": val=fields(data["fields"])
        if "id" in data: item_id=key(data["id"])
        if action=="move" and (type(data["direction"]) is not int or data["direction"] not in (-1,1)):
            raise ValueError("Неверное направление.")
        with closing(self.db()) as c:
            c.execute("BEGIN IMMEDIATE")
            try:
                actual=self._revision(c,pid)
                if actual!=revision:
                    raise Conflict("Чек-лист изменился. Обновите редакцию и повторите сохранение вручную.")
                changed=True
                if action=="seed":
                    if actual!=0 or c.execute("SELECT 1 FROM checklist_items WHERE project_id=? LIMIT 1",(pid,)).fetchone():
                        raise ValueError("Начальное заполнение доступно только для пустого чек-листа.")
                    for v in val:self._append(c,pid,v)
                elif action=="add":self._append(c,pid,val)
                else:
                    item=c.execute("SELECT * FROM checklist_items WHERE project_id=? AND id=?",(pid,item_id)).fetchone()
                    if not item:raise ValueError("Пункт не найден в этом проекте.")
                    if action=="restore":
                        if not item["archived"]:changed=False
                        else:
                            pos=c.execute("SELECT COALESCE(MAX(position),0)+1 FROM checklist_items WHERE project_id=?",(pid,)).fetchone()[0]
                            c.execute("UPDATE checklist_items SET archived=0,position=?,updated=? WHERE project_id=? AND id=?",(pos,time.time(),pid,item_id))
                    elif item["archived"]:
                        raise ValueError("Сначала восстановите пункт из архива.")
                    elif action=="archive":
                        c.execute("UPDATE checklist_items SET archived=1,updated=? WHERE project_id=? AND id=?",(time.time(),pid,item_id))
                    elif action=="update":
                        updates={k:v for k,v in val.items() if item[k]!=v}
                        if not updates:changed=False
                        else:
                            assignments=",".join('"'+k+'"=?' for k in updates)
                            c.execute("UPDATE checklist_items SET "+assignments+",updated=? WHERE project_id=? AND id=?",
                                      (*updates.values(),time.time(),pid,item_id))
                    else:
                        ordered=c.execute("SELECT id,position FROM checklist_items WHERE project_id=? AND archived=0 ORDER BY position,id",(pid,)).fetchall()
                        at=next(i for i,x in enumerate(ordered) if x["id"]==item_id)
                        other=at+data["direction"]
                        if not 0<=other<len(ordered):changed=False
                        else:
                            target=ordered[other];now=time.time()
                            c.execute("UPDATE checklist_items SET position=?,updated=? WHERE project_id=? AND id=?",(target["position"],now,pid,item_id))
                            c.execute("UPDATE checklist_items SET position=?,updated=? WHERE project_id=? AND id=?",(item["position"],now,pid,target["id"]))
                if changed:
                    c.execute("INSERT INTO revisions(project_id,revision) VALUES(?,?) ON CONFLICT(project_id) DO UPDATE SET revision=excluded.revision",(pid,actual+1))
                result=self._view(c,pid)
                c.execute("COMMIT")
                return result
            except BaseException:
                c.execute("ROLLBACK")
                raise
