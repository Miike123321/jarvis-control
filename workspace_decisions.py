"""Private local decision inbox. Recording a decision does not write external systems."""
from __future__ import annotations
import datetime,hashlib,json,os,re,sqlite3,stat,time,uuid
from contextlib import closing
from pathlib import Path
from project_workspace import safe_url

def txt(v,limit,required=False):
    if not isinstance(v,str) or len(v)>limit or (required and not v.strip()):raise ValueError("Некорректный текст")
    return v.strip()
def project(v):
    if not isinstance(v,str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}",v):raise ValueError("Некорректный проект")
    return v
class DecisionStore:
    def __init__(self,path):
        self.path=Path(path)
        try:
            fd=os.open(self.path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600);os.close(fd)
        except FileExistsError:pass
        st=self.path.lstat()
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077:raise PermissionError("Private decision database required")
        with closing(self.db()) as c:
            c.execute("CREATE TABLE IF NOT EXISTS local_decisions(id TEXT PRIMARY KEY, project_id TEXT NOT NULL, fingerprint TEXT NOT NULL UNIQUE, question TEXT NOT NULL, source_url TEXT NOT NULL, reason TEXT NOT NULL, options TEXT NOT NULL, status TEXT NOT NULL, revision INTEGER NOT NULL, choice TEXT, note TEXT, followup TEXT, created REAL NOT NULL, updated REAL NOT NULL)")
            c.execute("CREATE TABLE IF NOT EXISTS local_decision_events(event_id TEXT PRIMARY KEY,decision_id TEXT NOT NULL,revision INTEGER NOT NULL,status TEXT NOT NULL,at REAL NOT NULL,choice TEXT,note TEXT,followup TEXT)")
    def db(self):
        c=sqlite3.connect(self.path,timeout=10,isolation_level=None);c.row_factory=sqlite3.Row;return c
    @staticmethod
    def item(r):
        d=dict(r);d.pop("fingerprint",None);d["options"]=json.loads(d["options"]);return d
    def list(self,project_id=None):
        with closing(self.db()) as c:
            if project_id is None: rows=c.execute("SELECT * FROM local_decisions ORDER BY CASE status WHEN 'proposed' THEN 0 WHEN 'deferred' THEN 1 ELSE 2 END, updated DESC").fetchall()
            else: rows=c.execute("SELECT * FROM local_decisions WHERE project_id=? ORDER BY updated DESC",(project(project_id),)).fetchall()
        return [self.item(r) for r in rows]
    def create(self,project_id,question,source_url,reason,options):
        project_id=project(project_id);question=txt(question,600,True);reason=txt(reason,1200,True)
        if not safe_url(source_url):raise ValueError("Укажите подтверждённую HTTPS-ссылку на источник")
        if not isinstance(options,list) or not 2<=len(options)<=8:raise ValueError("Нужно от 2 до 8 вариантов")
        opts=[txt(x,300,True) for x in options]
        if len(set(opts))!=len(opts):raise ValueError("Варианты должны различаться")
        fp=hashlib.sha256(json.dumps([project_id,question,source_url],ensure_ascii=False).encode()).hexdigest()
        data=json.dumps(opts,ensure_ascii=False)
        with closing(self.db()) as c:
            c.execute("BEGIN IMMEDIATE")
            try:
                old=c.execute("SELECT * FROM local_decisions WHERE fingerprint=?",(fp,)).fetchone()
                if old:
                    if old["options"]!=data or old["reason"]!=reason:raise ValueError("Такое решение уже есть; данные отличаются")
                    c.execute("COMMIT");return self.item(old)
                ident=str(uuid.uuid4());now=time.time()
                c.execute("INSERT INTO local_decisions(id,project_id,fingerprint,question,source_url,reason,options,status,revision,created,updated) VALUES(?,?,?,?,?,?,?,'proposed',1,?,?)",(ident,project_id,fp,question,source_url,reason,data,now,now))
                c.execute("INSERT INTO local_decision_events VALUES(?,?,1,'proposed',?,NULL,NULL,NULL)",(str(uuid.uuid4()),ident,now))
                row=c.execute("SELECT * FROM local_decisions WHERE id=?",(ident,)).fetchone();c.execute("COMMIT");return self.item(row)
            except Exception:c.execute("ROLLBACK");raise
    def resolve(self,ident,expected_revision,status,choice="",note="",followup=""):
        if status not in ("approved","rejected","deferred"):raise ValueError("Неизвестное решение")
        note=txt(note,800);followup=txt(followup,10)
        if status=="deferred":
            if not followup:raise ValueError("Укажите дату повторной проверки")
            datetime.date.fromisoformat(followup)
        elif followup:raise ValueError("Дата нужна только для отложенного решения")
        with closing(self.db()) as c:
            c.execute("BEGIN IMMEDIATE")
            try:
                r=c.execute("SELECT * FROM local_decisions WHERE id=?",(ident,)).fetchone()
                if not r:raise KeyError("Решение не найдено")
                if r["revision"]!=expected_revision or r["status"] not in ("proposed","deferred"):raise ValueError("Решение уже изменилось")
                if status=="approved" and choice not in json.loads(r["options"]):raise ValueError("Выберите один из вариантов")
                if status!="approved":choice=""
                revision=expected_revision+1;now=time.time()
                c.execute("UPDATE local_decisions SET status=?,revision=?,choice=?,note=?,followup=?,updated=? WHERE id=?",(status,revision,choice,note,followup,now,ident))
                c.execute("INSERT INTO local_decision_events VALUES(?,?,?,?,?,?,?,?)",(str(uuid.uuid4()),ident,revision,status,now,choice,note,followup))
                row=c.execute("SELECT * FROM local_decisions WHERE id=?",(ident,)).fetchone();c.execute("COMMIT");return self.item(row)
            except Exception:c.execute("ROLLBACK");raise
