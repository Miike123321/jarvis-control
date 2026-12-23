"""Explicit, revision-bound registration of an already approved local project packet."""
import hashlib,json,time,re
from pathlib import Path
from contextlib import closing
from cloud_project_ops import CloudOps,iid
from project_intake_runner import IntakeService
def packed_view(root,run_id,revision,digest,service=None):
 iid(run_id)
 root=Path(root);service=service or IntakeService(root/"intake.sqlite",root/"intake-queue.sqlite")
 v=service.view(run_id)
 if v["phase"]!="approved_local" or v["plan"]["revision"]!=revision or v["approved_result"]!=digest or v["result_digest"]!=digest or v["steps"][-1]["status"]!="done":raise ValueError("Нужен текущий пакет, прошедший контроль и утверждённый владельцем")
 return v
def key(run_id,digest):return "intake-"+hashlib.sha256((run_id+":"+digest).encode()).hexdigest()[:32]
def status(root,run_id,digest):
 if not digest:return None
 p=Path(root)/"cloud-project-ops.sqlite"
 if not p.exists():return None
 q=CloudOps(p);q.status()
 with closing(q.db()) as c:
  r=c.execute("SELECT id,status,result,checkpoint FROM cloud_ops WHERE id=?",(key(run_id,digest),)).fetchone()
 return dict(r) if r else None
def queue(root,run_id,revision,digest,service=None):
 v=packed_view(root,run_id,revision,digest,service);name=str(v["plan"]["fields"]["name"])[:180];opid=key(run_id,digest)
 op={"kind":"register_intake","run_id":run_id,"revision":revision,"result_digest":digest}
 data=json.dumps([op],ensure_ascii=False,separators=(",",":"));q=CloudOps(Path(root)/"cloud-project-ops.sqlite")
 with closing(q.db()) as c:
  c.execute("BEGIN IMMEDIATE")
  try:
   prev=c.execute("SELECT ops FROM cloud_ops WHERE id=?",(opid,)).fetchone()
   if prev and prev["ops"]!=data:raise ValueError("Пакет изменился")
   if not prev:c.execute("INSERT INTO cloud_ops(id,project_id,project_name,body,ops,source,status,created,updated) VALUES(?,?,?,?,?,'owner_local_intake','queued',?,?)",(opid,"intake-"+run_id,name,"Зарегистрировать утверждённый проект в реестре, создать паспорт и этапы Trello.",data,time.time(),time.time()))
   c.execute("COMMIT")
  except Exception:c.execute("ROLLBACK");raise
 return status(root,run_id,digest)
def prepare(root,opid,token):
 q=CloudOps(Path(root)/"cloud-project-ops.sqlite")
 with closing(q.db()) as c:r=c.execute("SELECT ops,checkpoint FROM cloud_ops WHERE id=? AND token=? AND status='running' AND lease>? AND source='owner_local_intake'",(opid,token,time.time())).fetchone()
 if not r:raise ValueError("Нет действующего подтверждения")
 data=json.loads(r["ops"])
 if len(data)!=1 or data[0]["kind"]!="register_intake":raise ValueError("Некорректная команда")
 o=data[0];v=packed_view(root,o["run_id"],o["revision"],o["result_digest"])
 return {"packet":v,"checkpoint":json.loads(r["checkpoint"]) if r["checkpoint"] else {}}
