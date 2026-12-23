"""Recover only previously accepted local queue records. Never retry an ambiguous effect."""
from __future__ import annotations
import sqlite3,time,json,threading,re,os,stat
from pathlib import Path
from contextlib import closing
from durable_tasks import DurableTasks
from project_intake import authorize_plan
import project_chat,project_intake_runner,artifact_export
IDS=re.compile(r"^[A-Za-z0-9_.:-]{1,180}$")
def safe_id(x):return isinstance(x,str) and bool(IDS.fullmatch(x))
def connect(p,readonly=False):
 p=Path(p);st=p.lstat()
 if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077:raise PermissionError("private database required")
 c=sqlite3.connect(p.as_uri()+"?mode=ro",uri=True,timeout=10,isolation_level=None) if readonly else sqlite3.connect(p,timeout=10,isolation_level=None);c.row_factory=sqlite3.Row;return c
def table(c,n):return bool(c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(n,)).fetchone())
def task_status(state,lease,now):
 return "blocked" if state=="running" and (not isinstance(lease,(int,float)) or lease<=now) else state
def recover_chat(root):
 p=root/"pm-decisions.sqlite";qp=root/"project-chat-queue.sqlite"
 if not p.exists():return 0
 with closing(connect(p)) as c:
  if not table(c,"project_chat"):return 0
  rows=c.execute("SELECT id,task_id,status FROM project_chat WHERE status IN ('queued','running','done')").fetchall()
 if not rows:return 0
 service=project_chat.ProjectChat(p,qp)
 q=DurableTasks(str(qp));n=0
 try:
  for r in rows:
   rid=r["id"]
   if not safe_id(rid):continue
   t=q.db.execute("SELECT id,state,lease_until,payload FROM tasks WHERE idempotency_key=?",("project-chat:"+rid,)).fetchone()
   if t and json.loads(t["payload"])!={"request_id":rid}:continue
   if r["status"]=="queued" and not r["task_id"]:
    # Accepted request persisted before enqueue; no results or in-flight claim are recreated.
    tid=q.submit("project-chat:"+rid,{"request_id":rid},retry_safe=False)
    with closing(connect(p)) as c:
     n+=c.execute("UPDATE project_chat SET task_id=? WHERE id=? AND task_id IS NULL AND status='queued'",(tid,rid)).rowcount
   elif r["status"]=="done" and t and r["task_id"]==t["id"] and task_status(t["state"],t["lease_until"],time.time())=="blocked":
    # A local committed result is stronger evidence than a stale queue lease.
    def commit():
     changed=q.db.execute("UPDATE tasks SET state='succeeded',error=NULL,owner=NULL,lease_until=NULL,claim_token=NULL,updated=? WHERE id=? AND (state='blocked' OR (state='running' AND lease_until<=?))",(time.time(),t["id"],time.time())).rowcount
     if changed:q._event(t["id"],"result_recovered")
     return changed
    n+=q._atomic(commit)
   elif r["status"] in ("queued","running") and not t:
    with closing(connect(p)) as c:
     n+=c.execute("UPDATE project_chat SET status='blocked',answer=?,updated=? WHERE id=? AND status IN ('queued','running')",("Прерванная задача без подтверждённого результата. Повтор только по вашей команде.",time.time(),rid)).rowcount
 finally:q.close()
 return n
def recover_intake(root):
 p=root/"intake.sqlite"
 if not p.exists():return 0
 with closing(connect(p)) as c:
  if not table(c,"intake_runs"):return 0
  rows=c.execute("SELECT id,plan,author,approved FROM intake_runs WHERE phase='running'").fetchall()
 if not rows:return 0
 service=project_intake_runner.IntakeService(p,root/"intake-queue.sqlite");n=0
 for r in rows:
  try:
   plan=json.loads(r["plan"]);rev=plan["revision"]
   if not safe_id(r["id"]) or not safe_id(rev) or r["author"] not in ("codex","gemini") or r["approved"]!="local-owner:"+r["id"]+":"+rev:continue
   authorize_plan(plan,rev,r["approved"])
   with closing(connect(p)) as c:
    h=c.execute("SELECT plan FROM intake_history WHERE run_id=? AND revision=?",(r["id"],rev)).fetchone()
    if not h or h["plan"]!=r["plan"]:continue
    before=c.execute("SELECT count(*) FROM tasks WHERE idempotency_key LIKE ?",("intake:"+r["id"]+":"+rev+":%",)).fetchone()[0] if table(c,"tasks") else 0
   ids=service.ensure_tasks(r["id"],plan);n+=max(0,len(ids)-before)
  except (ValueError,KeyError,TypeError,sqlite3.Error):continue
 return n
def recover_exports(root):
 p=root/"artifact-exports.sqlite"
 if not p.exists():return 0
 with closing(connect(p)) as c:
  if not table(c,"artifact_exports"):return 0
  rows=c.execute("SELECT id,scope FROM artifact_exports WHERE state='queued'").fetchall()
 if not rows:return 0
 service=artifact_export.ArtifactService(root);q=DurableTasks(str(p));n=0
 try:
  for r in rows:
   if not safe_id(r["id"]) or not safe_id(r["scope"]):continue
   if q.db.execute("SELECT 1 FROM tasks WHERE idempotency_key=?",("export:"+r["id"],)).fetchone():continue
   try:
    record=service.row(r["scope"],r["id"]);service.check_current(record)
    q.submit("export:"+r["id"],{"id":r["id"],"scope":r["scope"]},retry_safe=False);n+=1
   except (ValueError,KeyError,TypeError):
    with closing(connect(p)) as c:c.execute("UPDATE artifact_exports SET state='failed',error='Редакция больше не подтверждена; нужен новый запрос.' WHERE id=? AND state='queued'",(r["id"],))
 finally:q.close()
 return n
QUEUES=(("chat","project-chat-queue.sqlite"),("intake","intake.sqlite"),("export","artifact-exports.sqlite"))
def needs_drain(root,db):
 p=root/db
 if not p.exists():return False
 with closing(connect(p)) as c:
  if not table(c,"tasks"):return False
  if c.execute("SELECT 1 FROM tasks WHERE state='running' AND lease_until>? LIMIT 1",(time.time(),)).fetchone():return False
  return bool(c.execute("SELECT 1 FROM tasks WHERE state='queued' AND attempts=0 OR state='running' AND lease_until<=? LIMIT 1",(time.time(),)).fetchone())
def recover(root):
 root=Path(root);out={}
 for key,fn in (("chat",recover_chat),("intake",recover_intake),("export",recover_exports)):
  try:out[key]=fn(root)
  except (OSError,sqlite3.Error,ValueError,TypeError,KeyError) as e:out[key]="blocked:"+type(e).__name__
 return out
def startup(root,*,launch=True):
 """Recover metadata once, then resume only queue entries accepted before restart.
 Never touch remote commands or cloud publish operations. Default lease logic blocks ambiguous running work.
 """
 root=Path(root);result=recover(root)
 if not launch:return result
 services={"chat":lambda:project_chat.ProjectChat(root/"pm-decisions.sqlite",root/"project-chat-queue.sqlite"),
 "intake":lambda:project_intake_runner.IntakeService(root/"intake.sqlite",root/"intake-queue.sqlite"),
 "export":lambda:artifact_export.ArtifactService(root)}
 def drain_when_safe(key,name):
  p=root/name
  try:
   if needs_drain(root,name):services[key]().kick();return
   if not p.exists():return
   with closing(connect(p,readonly=True)) as c:
    if not table(c,"tasks"):return
    # If a prior process died with a fresh lease, wait until its lease expires.
    # Never submit or repeat an in-flight model job.
    row=c.execute("SELECT max(lease_until) FROM tasks WHERE state='running'").fetchone()
    until=row[0] if row else None
   if until is None:return
   delay=max(0., min(500.,until-time.time()+1))
   def later():
    try:
     if needs_drain(root,name):services[key]().kick()
    except (OSError,ValueError,sqlite3.Error):pass
   t=threading.Timer(delay,later);t.daemon=True;t.start()
  except (OSError,ValueError,sqlite3.Error):pass
 for key,name in QUEUES:drain_when_safe(key,name)
 return result
def snapshot(root):
 root=Path(root);items=[];warnings=[];now=time.time()
 for key,name in QUEUES:
  p=root/name
  if not p.exists():continue
  try:
   with closing(connect(p,readonly=True)) as c:
    if not table(c,"tasks"):continue
    for r in c.execute("SELECT id,payload,state,lease_until,attempts,created,updated FROM tasks ORDER BY updated DESC LIMIT 60"):
     payload=json.loads(r["payload"]);project=None;ref=None
     if key=="chat":
      ref=payload.get("request_id");pd=root/"pm-decisions.sqlite"
      if safe_id(ref) and pd.exists():
       with closing(connect(pd,readonly=True)) as x:
        row=x.execute("SELECT project_id,status FROM project_chat WHERE id=?",(ref,)).fetchone()
        if row:project=row["project_id"]
     elif key=="intake":ref=payload.get("run")
     else:
      ref=payload.get("id");scope=payload.get("scope","")
      if isinstance(scope,str) and scope.startswith("project:"):project=scope.split(":",1)[1]
     items.append({"kind":key,"id":r["id"],"reference":ref if safe_id(ref) else None,"project":project if safe_id(project) else None,"step":payload.get("step") if key=="intake" and safe_id(payload.get("step")) else None,"status":task_status(r["state"],r["lease_until"],now),"attempts":r["attempts"],"updated":r["updated"]})
  except (ValueError,TypeError,OSError,sqlite3.Error):warnings.append(key)
 pd=root/"pm-decisions.sqlite"
 if pd.exists():
  try:
   known={r["reference"] for r in items if r["kind"]=="chat"}
   with closing(connect(pd,readonly=True)) as c:
    if table(c,"project_chat"):
     for r in c.execute("SELECT id,project_id,status,updated FROM project_chat WHERE status IN ('queued','running','blocked') ORDER BY updated DESC LIMIT 40"):
      if r["id"] not in known:
       items.append({"kind":"chat","id":r["id"],"reference":r["id"],"project":r["project_id"] if safe_id(r["project_id"]) else None,"step":None,"status":"needs_check","attempts":None,"updated":r["updated"]})
  except (ValueError,TypeError,OSError,sqlite3.Error):warnings.append("chat_records")
 p=root/"friday-offline.sqlite"
 if p.exists():
  try:
   with closing(connect(p,readonly=True)) as c:
    if table(c,"messages"):
     for r in c.execute("SELECT id,project_id,status,lease,updated FROM messages ORDER BY updated DESC LIMIT 40"):
      items.append({"kind":"offline","id":r["id"],"project":r["project_id"] if safe_id(r["project_id"]) else None,"reference":None,"step":None,"status":task_status(r["status"],r["lease"],now),"attempts":None,"updated":r["updated"]})
  except (ValueError,TypeError,OSError,sqlite3.Error):warnings.append("offline")
 p=root/"cloud-project-ops.sqlite"
 if p.exists():
  try:
   with closing(connect(p,readonly=True)) as c:
    if table(c,"cloud_ops"):
     for r in c.execute("SELECT id,project_id,status,lease,updated FROM cloud_ops ORDER BY updated DESC LIMIT 40"):
      st="needs_check" if r["status"]=="running" and r["lease"]<=now or r["status"]=="uncertain" else r["status"]
      items.append({"kind":"cloud","id":r["id"],"project":r["project_id"] if safe_id(r["project_id"]) else None,"reference":None,"step":None,"status":st,"attempts":None,"updated":r["updated"]})
  except (ValueError,TypeError,OSError,sqlite3.Error):warnings.append("cloud")
 # Legacy remote commands may have irreversible effects. Surface state but never re-run or expose commands.
 p=root/"state.sqlite"
 if p.exists():
  try:
   with closing(connect(p,readonly=True)) as c:
    if table(c,"remote_tasks"):
     for r in c.execute("SELECT id,status,created_at,started_at,finished_at FROM remote_tasks ORDER BY created_at DESC LIMIT 40"):
      import datetime
      ts=r["finished_at"] or r["started_at"] or r["created_at"];at=datetime.datetime.fromisoformat(ts.replace("Z","+00:00")).timestamp()
      st=r["status"]
      if st=="running" and now-at>900:st="needs_check"
      items.append({"kind":"remote","id":r["id"],"reference":None,"project":None,"step":None,"status":st,"attempts":None,"updated":at})
  except (ValueError,TypeError,OSError,sqlite3.Error):warnings.append("remote")
 counts={}
 for r in items:counts[r["status"]]=counts.get(r["status"],0)+1
 watch=sorted(items,key=lambda r:(r["status"] not in ("blocked","failed","needs_check","needs_approval","running","queued"),-r["updated"]))
 shown=watch[:80]
 from efficiency_auto import advise
 advice=advise(root,shown,now)
 return {"counts":counts,"items":shown,"warnings":warnings,"bounded_history":True,"updated":now,"efficiency":advice}
