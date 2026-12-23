"""Friday project chat: entirely local context, inference, and unapproved drafts."""
import json,os,re,sqlite3,stat,time,uuid,threading,subprocess,signal,hashlib
from pathlib import Path
from contextlib import closing
import project_bundle,portfolio_discussions
ID=re.compile(r"^[A-Za-z0-9_-]{1,80}$")
KINDS={"note","task","decision","document"}
LOCK=threading.Lock()
def ident(v):
 if not isinstance(v,str) or not ID.fullmatch(v):raise ValueError("Некорректный ID")
 return v
def txt(v,n):
 if not isinstance(v,str) or not v.strip() or len(v)>n:raise ValueError("Некорректный текст")
 return v.strip()
def pack(v):return json.dumps(v,ensure_ascii=False,separators=(",",":"),allow_nan=False)
def review_identity(draft):
 return "friday-review-"+ident(draft["id"])+"-"+str(draft["revision"])
def review_digest(draft):
 return hashlib.sha256(pack({k:draft[k] for k in ("id","project_id","kind","title","body","revision")}).encode()).hexdigest()
def read_only(path):
 p=Path(path);st=p.lstat()
 if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077:raise ValueError("Unsafe history store")
 c=sqlite3.connect(p.resolve().as_uri()+"?mode=ro",uri=True,timeout=2);c.row_factory=sqlite3.Row;return c
def online_history(root,project_id):
 try:
  with closing(read_only(Path(root)/"pm-decisions.sqlite")) as c:
   rows=c.execute("SELECT id,body,answer,created,quality FROM project_chat WHERE project_id=? AND status='done' AND answer IS NOT NULL ORDER BY created DESC LIMIT 3",(project_id,)).fetchall()
   out=[]
   for r in rows:
    try:q=json.loads(r["quality"] or "{}")
    except (TypeError,ValueError):q={}
    if q.get("status") in ("blocked","needs_owner","unavailable"):continue
    out.append({"id":r["id"],"created":r["created"],"body":r["body"],"answer":r["answer"],"source":"online","quality":q.get("status","unreviewed")})
   return out
 except (OSError,ValueError,sqlite3.Error):return []
def auto_history(root,project_id):
 # Only messages produced by AUTO, never explicit offline conversations.
 try:
  with closing(read_only(Path(root)/"route-events.sqlite")) as c:
   ids={r["id"] for r in c.execute("SELECT id FROM events WHERE project_id=? AND route='qwen' AND reason='короткий вопрос или сводка без внешних действий' ORDER BY created DESC LIMIT 10",(project_id,))}
  if not ids:return []
  with closing(read_only(Path(root)/"friday-offline.sqlite")) as c:
   rows=c.execute("SELECT id,body,answer,created FROM messages WHERE project_id=? AND status='done' AND answer IS NOT NULL ORDER BY created DESC LIMIT 20",(project_id,)).fetchall()
  return [{"body":r["body"][:500],"answer":r["answer"][:650],"created":r["created"],"source":"Qwen AUTO, unreviewed"} for r in rows if r["id"] in ids][:3]
 except (OSError,ValueError,sqlite3.Error):return []
def role_hint(question):
 terms=((r"бизнес[- ]аналитик|\bBA\b","BA: требования, сценарии, правила, исключения, критерии приёмки"),(r"\bPM\b|проджект|проектн\w+ менеджер","PM: этапы, зависимости, блокеры, следующие действия"),(r"\bPO\b|product owner|продакт","PO: ценность, приоритет, границы MVP, решение владельца"),(r"архитектор|architect","Architect: компоненты, связи, ограничения и риски"),(r"\bQA\b|тестировщик","QA: позитивные и негативные случаи, проверяемая приёмка"))
 return next((label for rx,label in terms if re.search(rx,question,re.I)), "PM/PO: конкретный ответ по текущему проекту")
def local_context(root,project_id,question,*,bundle=project_bundle.load,discussions=portfolio_discussions.read):
 ident(project_id);root=Path(root);p=root/"project-portfolio.json"
 st=p.lstat()
 if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077 or st.st_size>2_000_000:raise ValueError("Небезопасный срез")
 data=json.loads(p.read_text());item=next((x for x in data.get("projects",[]) if x.get("id")==project_id),None)
 if not item:raise ValueError("Проект не найден в локальном срезе")
 ctx={k:str(item.get(k,"") or "")[:500] for k in ("name","owner","status","deadline","action","related","passport")}
 ctx["role_hint"]=role_hint(question);ctx["project_id"]=project_id;ctx["registry_read_at"]=data.get("readAt","");ctx["bundle_verified_at"]=None;ctx["evidence"]=[]
 try:
  d=discussions().get("projects",{}).get(project_id,{})
  ctx["discussion"]={k:str(d.get(k,"") or "")[:500] for k in ("task","related","updatedAt")}
  ctx["waiting"]=[{k:str(x.get(k,""))[:220] for k in ("what","who","followup")} for x in d.get("waiting",[]) if isinstance(x,dict) and x.get("status")=="open"][:8]
 except (ValueError,OSError,TypeError):pass
 try:
  b=bundle(project_id);ctx["bundle_verified_at"]=b.get("verified_at");ctx["brief"]=str(b.get("brief",""))[:2200]
  terms={w for w in re.findall(r"[\w.-]{3,48}",question.casefold()) if w not in {"что","как","надо","сделать","проект","проекта","проекту","расскажи","покажи","этот","какие","какой","меня","мне","какая","нужно"}}
  def score(v):
   lower=str(v).casefold();return sum(t in lower for t in terms)
  candidates=[]
  for section,blocks in b.get("sections",{}).items():
   for v in blocks if isinstance(blocks,list) else []:
    if not isinstance(v,dict):continue
    title=str(v.get("title",""))[:180];body=str(v.get("body",""))[:650]
    rows=sorted(v.get("rows",[]) if isinstance(v.get("rows"),list) else [],key=score,reverse=True)[:4]
    slides=sorted(v.get("slides",[]) if isinstance(v.get("slides"),list) else [],key=score,reverse=True)[:3]
    item={"section":section,"title":title,"body":body}
    if rows:item["rows"]=[str(r)[:300] for r in rows]
    if slides:item["slides"]=[{k:str(x.get(k,""))[:220] for k in ("title","content","body")} for x in slides if isinstance(x,dict)]
    candidates.append((score(title)*3+score(body)+score(rows)+score(slides),item))
  candidates.sort(key=lambda x:x[0],reverse=True)
  for _,item in candidates[:10]:
   if len(pack(ctx))+len(pack(item))>9500:break
   ctx["evidence"].append(item)
 except (OSError,ValueError,KeyError,TypeError):pass
 return ctx
def model_ready(root):
 p=Path(root)/"local-llm";return (p/".venv/bin/python").is_file() and (p/"model/config.json").is_file() and any((p/"model").glob("*.safetensors"))
def run_local(root,context,history,body):
 root=Path(root);llm=root/"local-llm";script=Path(__file__).with_name("offline_infer.py")
 if not model_ready(root):raise RuntimeError("Локальная модель не установлена")
 env={k:v for k,v in os.environ.items() if k in ("PATH","HOME","USER","LOGNAME","TMPDIR","LANG","LC_ALL","LC_CTYPE")}
 env.update(HF_HOME=str(llm/"hf-cache"),HF_HUB_OFFLINE="1",TRANSFORMERS_OFFLINE="1",HF_HUB_DISABLE_TELEMETRY="1",PYTHONNOUSERSITE="1")
 history=[{"body":str(h.get("body",""))[:500],"answer":str(h.get("answer",""))[:650],"source":h.get("source","Friday-local"),"quality":h.get("quality","unreviewed")} for h in history[-3:]]
 payload=pack({"context":context,"history":history,"body":body})
 sandbox=Path("/usr/bin/sandbox-exec")
 if not sandbox.is_file():raise RuntimeError("Изоляция локальной сети недоступна")
 command=[str(sandbox),"-p","(version 1)(allow default)(deny network*)",str(llm/".venv/bin/python"),str(script),str(llm/"model")]
 p=subprocess.Popen(command,cwd=str(llm),env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,start_new_session=True)
 try:out,_=p.communicate(payload,timeout=120)
 except subprocess.TimeoutExpired:
  try:os.killpg(p.pid,signal.SIGTERM)
  except ProcessLookupError:pass
  try:p.communicate(timeout=3)
  except subprocess.TimeoutExpired:
   try:os.killpg(p.pid,signal.SIGKILL)
   except ProcessLookupError:pass
   p.communicate()
  raise RuntimeError("Локальная генерация остановлена по тайм-ауту")
 if p.returncode or len(out)>16000:raise RuntimeError("Локальная модель не подтвердила ответ")
 data=json.loads(out);return txt(data["answer"],6000)
class Offline:
 def __init__(self,root,*,runner=run_local,context=local_context):
  self.root=Path(root);self.path=self.root/"friday-offline.sqlite";self.runner=runner;self.context=context
  try:fd=os.open(self.path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600);os.close(fd)
  except FileExistsError:pass
  st=self.path.lstat()
  if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077:raise PermissionError("private local database required")
  with closing(self.db()) as c:c.executescript("""CREATE TABLE IF NOT EXISTS messages(id TEXT PRIMARY KEY,project_id TEXT NOT NULL,body TEXT NOT NULL,context TEXT NOT NULL,status TEXT NOT NULL,answer TEXT,created REAL NOT NULL,updated REAL NOT NULL,lease REAL,token TEXT);CREATE TABLE IF NOT EXISTS drafts(id TEXT PRIMARY KEY,project_id TEXT NOT NULL,message_id TEXT NOT NULL,kind TEXT NOT NULL,title TEXT NOT NULL,body TEXT NOT NULL,revision INTEGER NOT NULL,state TEXT NOT NULL,created REAL NOT NULL,updated REAL NOT NULL,UNIQUE(message_id,kind));""")
 def db(self):
  c=sqlite3.connect(self.path,isolation_level=None,timeout=10);c.row_factory=sqlite3.Row;return c
 def expire(self,c):
  c.execute("UPDATE messages SET status='blocked',answer='Локальная задача была прервана. Повторите новым сообщением; автоматически не запускаю.',token=NULL,lease=NULL,updated=? WHERE status='running' AND lease<=?",(time.time(),time.time()))
 def view(self,project_id):
  ident(project_id)
  with closing(self.db()) as c:
   self.expire(c);rows=c.execute("SELECT id,project_id,body,status,answer,created,updated FROM messages WHERE project_id=? ORDER BY created DESC LIMIT 30",(project_id,)).fetchall()
   drafts=[dict(x) for x in c.execute("SELECT * FROM drafts WHERE project_id=? ORDER BY updated DESC LIMIT 40",(project_id,))]
  for draft in drafts:
   if draft["state"]=="needs_review":draft.update(self.review_status(draft))
  try:
   ctx=self.context(self.root,project_id,"");snap={"registry_read_at":ctx.get("registry_read_at"),"bundle_verified_at":ctx.get("bundle_verified_at"),"evidence_count":len(ctx.get("evidence",[]))}
  except (ValueError,OSError,KeyError,TypeError):snap={}
  return {"messages":[dict(r)|{"quality":{"status":"offline_unreviewed","author":"Qwen"} if r["answer"] and r["status"]=="done" else None} for r in reversed(rows)],"drafts":drafts,"model_ready":model_ready(self.root),"snapshot":snap,"mode":"offline-local"}
 def review_draft(self,project_id,id,revision):
  ident(project_id);ident(id)
  if type(revision) is not int:raise ValueError("Неверная редакция")
  with closing(self.db()) as c:
   row=c.execute("SELECT * FROM drafts WHERE project_id=? AND id=? AND revision=? AND state='needs_review'",(project_id,id,revision)).fetchone()
  if not row:raise ValueError("Черновик или редакция не найдены; сначала передайте на проверку.")
  draft=dict(row);return {k:draft[k] for k in ("id","project_id","kind","title","body","revision")}|{"request_id":review_identity(draft),"digest":review_digest(draft)}
 def review_status(self,draft):
  rid=review_identity(draft)
  try:
   with closing(read_only(self.root/"pm-decisions.sqlite")) as c:
    r=c.execute("SELECT context,status,quality FROM project_chat WHERE project_id=? AND id=?",(draft["project_id"],rid)).fetchone()
   if not r:return {"review_status":"not_sent"}
   h=json.loads(r["context"]).get("friday_handoff",{})
   if h.get("digest")!=review_digest(draft):return {"review_status":"blocked"}
   q=json.loads(r["quality"] or "{}")
   state="passed" if r["status"]=="done" and q.get("status")=="passed" else "blocked" if r["status"] in ("done","blocked") else r["status"]
   return {"review_status":state,"review_request_id":rid}
  except (OSError,ValueError,sqlite3.Error):return {"review_status":"not_sent"}
 def submit(self,project_id,request_id,body):
  ident(project_id);ident(request_id);body=txt(body,4000)
  with closing(self.db()) as c:
   old=c.execute("SELECT project_id,body FROM messages WHERE id=?",(request_id,)).fetchone()
   if old:
    if old["project_id"]!=project_id or old["body"]!=body:raise ValueError("ID уже использован")
    return {"id":request_id}
  ctx=self.context(self.root,project_id,body)
  with closing(self.db()) as c:
   c.execute("BEGIN IMMEDIATE")
   try:
    old=c.execute("SELECT project_id,body FROM messages WHERE id=?",(request_id,)).fetchone()
    if old and (old["project_id"]!=project_id or old["body"]!=body):raise ValueError("ID уже использован")
    if not old:c.execute("INSERT INTO messages(id,project_id,body,context,status,created,updated) VALUES(?,?,?,?,'queued',?,?)",(request_id,project_id,body,pack(ctx),time.time(),time.time()))
    c.execute("COMMIT")
   except Exception:c.execute("ROLLBACK");raise
  return {"id":request_id}
 def kick(self):threading.Thread(target=self.drain,daemon=True,name="friday-offline").start()
 def drain(self):
  with LOCK:
   while True:
    with closing(self.db()) as c:
     c.execute("BEGIN IMMEDIATE")
     try:
      self.expire(c);r=c.execute("SELECT * FROM messages WHERE status='queued' ORDER BY created,id LIMIT 1").fetchone()
      if not r:c.execute("COMMIT");return
      token=uuid.uuid4().hex;c.execute("UPDATE messages SET status='running',token=?,lease=?,updated=? WHERE id=?",(token,time.time()+150,time.time(),r["id"]));c.execute("COMMIT")
      past=[dict(x)|{"source":"Friday-local","quality":"offline_unreviewed"} for x in c.execute("SELECT id,body,answer,created FROM messages WHERE project_id=? AND status='done' AND id<>? ORDER BY created DESC LIMIT 3",(r["project_id"],r["id"])).fetchall()]
     except Exception:c.execute("ROLLBACK");raise
    past=sorted(past+online_history(self.root,r["project_id"]),key=lambda x:(x["created"],x["id"]))[-3:]
    try:answer=txt(self.runner(self.root,json.loads(r["context"]),past,r["body"]),6000);status="done"
    except Exception:answer="Не удалось получить локальный ответ. Внешние модели не вызываются. Проверьте доступность Qwen.";status="blocked"
    with closing(self.db()) as c:c.execute("UPDATE messages SET status=?,answer=?,updated=?,lease=NULL,token=NULL WHERE id=? AND status='running' AND token=? AND lease>?",(status,answer,time.time(),r["id"],token,time.time()))
 def save(self,project_id,message_id,kind,title,body):
  ident(project_id);ident(message_id)
  if kind not in KINDS:raise ValueError("Неизвестный вид черновика")
  title=txt(title,160);body=txt(body,6000)
  with closing(self.db()) as c:
   c.execute("BEGIN IMMEDIATE")
   try:
    m=c.execute("SELECT 1 FROM messages WHERE id=? AND project_id=? AND status='done'",(message_id,project_id)).fetchone()
    if not m:raise ValueError("Ответ не найден в проекте")
    old=c.execute("SELECT * FROM drafts WHERE message_id=? AND kind=?",(message_id,kind)).fetchone()
    if old:
     if old["body"]!=body or old["title"]!=title:raise ValueError("Черновик уже сохранён; измените его отдельно.")
     c.execute("COMMIT");return dict(old)
    id=uuid.uuid4().hex;now=time.time()
    c.execute("INSERT INTO drafts VALUES(?,?,?,?,?,?,1,'draft',?,?)",(id,project_id,message_id,kind,title,body,now,now));r=c.execute("SELECT * FROM drafts WHERE id=?",(id,)).fetchone();c.execute("COMMIT");return dict(r)
   except Exception:c.execute("ROLLBACK");raise
 def revise(self,project_id,id,revision,title,body,action):
  ident(project_id);ident(id);title=txt(title,160);body=txt(body,6000)
  if action not in ("edit","review") or type(revision) is not int:raise ValueError("Некорректная команда")
  with closing(self.db()) as c:
   newstate="needs_review" if action=="review" else "draft"
   if c.execute("UPDATE drafts SET title=?,body=?,revision=revision+1,state=?,updated=? WHERE id=? AND project_id=? AND revision=? AND state IN ('draft','needs_review')",(title,body,newstate,time.time(),id,project_id,revision)).rowcount!=1:raise ValueError("Черновик изменился")
   return dict(c.execute("SELECT * FROM drafts WHERE id=?",(id,)).fetchone())
def resume(root):
 if (Path(root)/"friday-offline.sqlite").exists():
  s=Offline(root)
  with closing(s.db()) as c:
   s.expire(c)
   if c.execute("SELECT 1 FROM messages WHERE status='queued' LIMIT 1").fetchone():s.kick()
