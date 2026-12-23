"""Local JARVIS Watch: strict scope, event ingestion, deduplicated private alert outbox."""
from __future__ import annotations
import hashlib,json,os,re,sqlite3,stat,time,secrets
from contextlib import closing
from pathlib import Path
from datetime import datetime,timezone,timedelta
from zoneinfo import ZoneInfo
from watch_triage import WatchSignal,triage

EXCLUDED=re.compile(os.environ.get("JARVIS_WATCH_EXCLUDE_REGEX",r"\b(?:excluded|исключено)\b"),re.I)
URGENT=re.compile(r"\b(?:срочн\w*|термінов\w*|немедленно|невідкладно|прямо сейчас|asap|urgent|critical|авари\w*|блокиру\w*|заблокир\w*|заблокован\w*|простой|критичн\w*)\b",re.I)
ACTION=re.compile(r"\b(?:нуж(?:ен|на|но)\s+(?:тво[йеёя]|ваш\w*|вас)\s+(?:ответ|решение|согласие|подтверждение|помощь)|требуется\s+(?:твое|ваше)\s+решение|потрібн\w*\s+(?:твій|ваш\w*)\s+(?:відповідь|рішення|підтвердження)|подтверди(?:те)?|согласуй(?:те)?|утверди(?:те)?|разреши(?:те)?|реши(?:те)?|прими решение|погодь(?:те)?|підтвердь|підтвердіть|затвердь|затвердіть|виріши|вирішіть|need your (?:approval|decision|response)|please (?:approve|confirm|decide))\b",re.I)
NEGATIVE=re.compile(r"\b(?:не\s+(?:срочно|терміново|нужно|требуется)|не\s+надо|вопрос\s+закрыт|уже\s+(?:решили|согласовали|ответил\w*|устранили)|вирішено|скасовано|no longer urgent|already resolved|resolved|no action needed)\b",re.I)
OWNER_NAMES=os.environ.get("JARVIS_OWNER_NAMES","Владелец,Owner").split(",")
ADDRESS=re.compile(r"^\s*(?:"+"|".join(re.escape(n.strip()) for n in OWNER_NAMES if n.strip())+r")\s*[,!:\-]",re.I)
INCIDENT=re.compile(r"\b(?:авари\w*|простой|критичн\w*|critical|incident)\b",re.I)
ROUTINE=re.compile(r"^\s*(?:ежедневн\w*|щоденн\w*|отч[её]т|звіт|дайджест|digest|daily report)\b",re.I)
STOP=set("владелец owner тож нужно надо нужен нужна срочно терміново пожалуйста решение ответ согласуй подтверди утверди разреши прямо сейчас блокирует вопрос твой ваше твое ваш терміново asap urgent please need your approval decision response подтвердить".split())
def now():return time.time()
def read_allowed(root):
    root=Path(root);cfg=json.loads((root/"config.json").read_text());chats=cfg.get("allowed")
    if not isinstance(chats,list) or not chats:raise ValueError("empty_allowlist")
    ids=[x.get("id") if isinstance(x,dict) else None for x in chats]
    if any(type(x) is not int or x==0 for x in ids) or len(ids)!=len(set(ids)):raise ValueError("invalid_allowlist")
    digest=hashlib.sha256(json.dumps(sorted(ids),separators=(",",":")).encode("ascii")).hexdigest()
    if digest!=(root/"approved-allowlist.sha256").read_text().strip():raise ValueError("allowlist_changed")
    scoped={str(x["id"]):str(x.get("name") or "")[:180] for x in chats if not EXCLUDED.search(str(x.get("name") or ""))}
    return scoped,len(chats)-len(scoped)
def private_db(path):
    p=Path(path)
    try:fd=os.open(p,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600);os.close(fd)
    except FileExistsError:pass
    st=p.lstat()
    if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077:raise PermissionError("private_db_required")
    return p
def scrub(text):
    text=re.sub(r"[\x00-\x1f\x7f]+"," ",str(text))
    text=re.sub(r"(?i)(?:password|пароль|token|токен|api[_ -]?key|secret|ключ)\s*[:=]\s*\S+","[секрет скрыт]",text)
    text=re.sub(r"[A-Za-z0-9_-]{24,}","[идентификатор скрыт]",text)
    text=re.sub(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}","[email скрыт]",text)
    text=re.sub(r"(?<!\w)\+?\d[\d ()-]{8,}\d(?!\w)","[номер скрыт]",text)
    return " ".join(text.split())[:450]
def keywords(text,username=""):
    words=re.findall(r"[\w-]{3,}",text.casefold())
    return sorted({hashlib.sha256(x.encode()).hexdigest()[:16] for x in words if x not in STOP and not x.startswith("срочн") and not x.startswith("термінов") and x!=str(username).casefold() and len(x)<24})
def source_link(chat_id,msg_id):
    if re.fullmatch(r"-100\d+",chat_id) and type(msg_id) is int:return "https://t.me/c/"+chat_id[4:]+"/"+str(msg_id)
    return None
def near_deadline(text,message_at=None):
    t=now();original=t if message_at is None else message_at
    relative=re.search(r"(?:через|в течение|протягом|за)\s+(\d{1,2})\s*(?:минут\w*|хвилин\w*|мин\b|хв\b)",text,re.I)
    if relative:
        m=(original+int(relative[1])*60-t)/60
        return m if 0<=m<=60 else None
    if re.search(r"\b(?:завтра|послезавтра|наступного дня|tomorrow)\b",text,re.I):return None
    absolute=re.search(r"\b(?:до|к|by)\s+(\d{1,2}):(\d{2})\b",text,re.I)
    if absolute and int(absolute[1])<24 and int(absolute[2])<60:
        d=datetime.fromtimestamp(original,ZoneInfo("Europe/Kyiv"));end=d.replace(hour=int(absolute[1]),minute=int(absolute[2]),second=0,microsecond=0);m=(end.timestamp()-t)/60
        return m if 0<=m<=60 else None
    return None
def classify(text,*,mentioned=False,username="",chat_id="",message_id=0,message_at=None):
    text=str(text or "")[:4000]
    direct=bool(mentioned or (username and re.search(r"(?<!\w)@"+re.escape(username)+r"\b",text,re.I)) or ADDRESS.search(text))
    deadline=near_deadline(text,message_at);urgent=bool(URGENT.search(text)) or deadline is not None;action=bool(ACTION.search(text))
    if not direct or not urgent:return {"decision":"ignore","reason":"not_urgent_owner_action"}
    if NEGATIVE.search(text) or ROUTINE.search(text):
        return {"decision":"review","reason":"mixed_signal","excerpt":scrub(text)} if action else {"decision":"ignore","reason":"routine_or_resolved"}
    words=keywords(text,username)
    if not action or len(words)<2:return {"decision":"review","reason":"needs_context","excerpt":scrub(text)}
    kind="incident" if INCIDENT.search(text) else "deadline" if deadline is not None else "blocked_decision"
    s=WatchSignal(chat_id,str(message_id),"",kind,True,True,severity=3 if kind=="incident" or deadline is not None and deadline<=15 else 2,minutes_to_deadline=deadline)
    if triage(s,{chat_id})["decision"]!="candidate":return {"decision":"ignore","reason":"below_threshold"}
    return {"decision":"candidate","reason":"Прямое обращение и срок в течение часа; требуется решение." if deadline is not None else "Прямое обращение, срочность и просьба о решении.","action":"Прочитать исходное сообщение и дать требуемое решение.","excerpt":scrub(text),"severity":s.severity,"kind":kind,"words":words}
class WatchStore:
    def __init__(self,path):
        self.path=private_db(path)
        with closing(self.db()) as c:
            c.execute("CREATE TABLE IF NOT EXISTS watch_meta(key TEXT PRIMARY KEY,value TEXT NOT NULL)")
            c.execute("CREATE TABLE IF NOT EXISTS seen(chat_id TEXT NOT NULL,message_id INTEGER NOT NULL,at REAL NOT NULL,decision TEXT NOT NULL,PRIMARY KEY(chat_id,message_id))")
            c.execute("CREATE TABLE IF NOT EXISTS alerts(id TEXT PRIMARY KEY,chat_id TEXT NOT NULL,message_id INTEGER NOT NULL,chat_name TEXT NOT NULL,message_at REAL NOT NULL,created REAL NOT NULL,excerpt TEXT NOT NULL,reason TEXT NOT NULL,action TEXT NOT NULL,kind TEXT NOT NULL,severity INTEGER NOT NULL,words TEXT NOT NULL,state TEXT NOT NULL,token TEXT,claimed REAL,sent REAL,feedback TEXT,source_url TEXT)")
            c.execute("CREATE TABLE IF NOT EXISTS review_queue(chat_id TEXT NOT NULL,message_id INTEGER NOT NULL,chat_name TEXT NOT NULL,at REAL NOT NULL,excerpt TEXT NOT NULL,PRIMARY KEY(chat_id,message_id))")
            c.execute("INSERT OR IGNORE INTO watch_meta VALUES('enabled','1')")
            c.execute("INSERT OR IGNORE INTO watch_meta VALUES('start',?)",(str(now()),))
    def db(self):
        c=sqlite3.connect(self.path,isolation_level=None,timeout=10);c.row_factory=sqlite3.Row;return c
    def meta(self,key,default=None):
        with closing(self.db()) as c:r=c.execute("SELECT value FROM watch_meta WHERE key=?",(key,)).fetchone()
        return r["value"] if r else default
    def set_meta(self,key,value):
        with closing(self.db()) as c:c.execute("INSERT INTO watch_meta VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(key,str(value)))
    def enabled(self):return self.meta("enabled","0")=="1"
    def health(self,state,**facts):
        self.set_meta("health",json.dumps({"state":state,"at":now(),**facts},ensure_ascii=False))
    def expire(self,c):
        t=now()
        # Dot checks every 30 minutes; keep a candidate for 45 minutes only on this delivery route.
        # Event ingestion is still limited to fresh (15-minute) messages.
        ttl=2700 if self.meta("delivery_mode")=="dot" else 900
        c.execute("UPDATE alerts SET state='expired' WHERE state='pending' AND message_at<?",(t-ttl,))
        c.execute("UPDATE alerts SET state='uncertain' WHERE state='claimed' AND claimed<?",(t-300,))
        # Keep bounded metadata and candidate excerpts; no historical rereads.
        c.execute("DELETE FROM seen WHERE at<?",(t-7*86400,));c.execute("DELETE FROM review_queue WHERE at<?",(t-86400,))
        c.execute("DELETE FROM alerts WHERE created<? AND state NOT IN ('pending','claimed')",(t-14*86400,))
    def ingest(self,allowed,chat_id,msg_id,message_at,text,*,mentioned=False,username=""):
        if chat_id not in allowed or type(msg_id) is not int or msg_id<=0:return "out_of_scope"
        if not self.enabled():return "paused"
        t=now()
        if message_at<float(self.meta("start",str(t))) or message_at<t-900 or message_at>t+60:return "stale"
        cnd=classify(text,mentioned=mentioned,username=username,chat_id=chat_id,message_id=msg_id,message_at=message_at)
        with closing(self.db()) as c:
            c.execute("BEGIN IMMEDIATE")
            try:
                if c.execute("SELECT 1 FROM seen WHERE chat_id=? AND message_id=?",(chat_id,msg_id)).fetchone():
                    c.execute("COMMIT");return "duplicate"
                decision=cnd["decision"]
                if decision=="candidate":
                    current=set(cnd["words"]);duplicate=False
                    for old in c.execute("SELECT words,severity FROM alerts WHERE chat_id=? AND kind=? AND created>? AND state<>'expired'",(chat_id,cnd["kind"],t-5400)):
                        prior=set(json.loads(old["words"]));inter=len(current&prior);similar=inter/max(1,len(current|prior))
                        if similar>=.48 and cnd["severity"]<=old["severity"]:duplicate=True;break
                    if duplicate:decision="incident_repeat"
                    else:
                        id="watch-"+hashlib.sha256(f"{chat_id}:{msg_id}".encode()).hexdigest()[:24]
                        c.execute("INSERT INTO alerts(id,chat_id,message_id,chat_name,message_at,created,excerpt,reason,action,kind,severity,words,state,source_url) VALUES(?,?,?,?,?,?,?,?,?,?,?,?, 'pending',?)",(id,chat_id,msg_id,allowed[chat_id],message_at,t,cnd["excerpt"],cnd["reason"],cnd["action"],cnd["kind"],cnd["severity"],json.dumps(cnd["words"]),source_link(chat_id,msg_id)))
                elif decision=="review":
                    c.execute("INSERT OR IGNORE INTO review_queue VALUES(?,?,?,?,?)",(chat_id,msg_id,allowed[chat_id],t,cnd["excerpt"]))
                c.execute("INSERT INTO seen VALUES(?,?,?,?)",(chat_id,msg_id,t,decision));c.execute("COMMIT");return decision
            except Exception:c.execute("ROLLBACK");raise
    def claim(self,limit=3):
        if not self.enabled():return []
        limit=min(3,max(1,int(limit)))
        with closing(self.db()) as c:
            c.execute("BEGIN IMMEDIATE")
            try:
                self.expire(c)
                rows=c.execute("SELECT id,chat_name,message_id,message_at,excerpt,reason,action,source_url FROM alerts WHERE state='pending' ORDER BY severity DESC,created LIMIT ?",(limit,)).fetchall();out=[]
                for row in rows:
                    token=secrets.token_hex(16)
                    c.execute("UPDATE alerts SET state='claimed',token=?,claimed=? WHERE id=? AND state='pending'",(token,now(),row["id"]));out.append(dict(row)|{"token":token})
                c.execute("COMMIT");return out
            except Exception:c.execute("ROLLBACK");raise
    def ack(self,id,token,state):
        if state not in ("sent","rejected","uncertain"):raise ValueError("invalid_ack")
        with closing(self.db()) as c:
            changed=c.execute("UPDATE alerts SET state=?,token=NULL,sent=? WHERE id=? AND token=? AND state='claimed'",("pending" if state=="rejected" else state,now() if state=="sent" else None,id,token)).rowcount
            if changed!=1:raise ValueError("stale_delivery")
    def status(self,include_history=False):
        with closing(self.db()) as c:
            self.expire(c);counts={r[0]:r[1] for r in c.execute("SELECT state,count(*) FROM alerts GROUP BY state")}
            review=c.execute("SELECT count(*) FROM review_queue").fetchone()[0];seen=c.execute("SELECT count(*) FROM seen").fetchone()[0]
            history=[dict(x) for x in c.execute("SELECT id,chat_name,message_id,message_at,excerpt,reason,action,state,feedback,source_url FROM alerts ORDER BY created DESC LIMIT 30")] if include_history else []
            semantic=[]
            if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='semantic_reviews'").fetchone():
                semantic=[dict(r) for r in c.execute("SELECT q.chat_name,q.message_id,q.at,q.excerpt,s.result,s.latency FROM review_queue q JOIN semantic_reviews s ON q.chat_id=s.chat_id AND q.message_id=s.message_id ORDER BY q.at DESC LIMIT 20")] if include_history else []
        model=json.loads(self.meta("semantic_status","{}"))
        if model.get("at") and now()-model["at"]>180:model["state"]="offline"
        h=json.loads(self.meta("health","{}"));h["age_seconds"]=round(now()-h["at"]) if h.get("at") else None
        if h.get("age_seconds") is not None and h["age_seconds"]>75:h["state"]="offline"
        return {"enabled":self.enabled(),"health":h,"counts":counts,"needs_context":review,"seen":seen,"history":history,"mode":"strict-local","semantic":model,"semantic_reviews":semantic,"delivery":self.meta("delivery","Не настроена")}
    def feedback(self,id,value):
        if value not in ("useful","not_useful"):raise ValueError("invalid_feedback")
        with closing(self.db()) as c:
            if c.execute("UPDATE alerts SET feedback=? WHERE id=?",(value,id)).rowcount!=1:raise ValueError("unknown_alert")
    def reconcile(self,collector_db,allowed,username=""):
        # Incremental local recovery from the already permitted collector, never re-read all chats.
        p=Path(collector_db)
        if not p.exists():return 0
        with closing(sqlite3.connect("file:"+str(p.resolve())+"?mode=ro",uri=True,timeout=5)) as c:
            c.row_factory=sqlite3.Row;upper=c.execute("SELECT COALESCE(MAX(rowid),0) FROM messages").fetchone()[0]
            old=self.meta("collector_cursor")
            if old is None:self.set_meta("collector_cursor",upper);return 0
            old=int(old)
            if upper<=old:return 0
            q="SELECT rowid,chat_id,message_id,message_utc,text FROM messages WHERE rowid>? AND rowid<=? AND chat_id IN ("+",".join("?" for _ in allowed)+") ORDER BY rowid LIMIT 500"
            rows=c.execute(q,(old,upper,*allowed)).fetchall()
        total=0
        for r in rows:
            try:at=datetime.fromisoformat(r["message_utc"].replace("Z","+00:00")).timestamp()
            except (TypeError,ValueError):at=0
            decision=self.ingest(allowed,str(r["chat_id"]),r["message_id"],at,r["text"],username=username)
            if decision=="candidate":total+=1
        self.set_meta("collector_cursor",rows[-1]["rowid"] if len(rows)==500 else upper)
        return total
