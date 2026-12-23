"""Explicit owner-approved local artifact handoff to connector-enabled Dot."""
from __future__ import annotations
import json,hashlib,time,re,sqlite3
from pathlib import Path
from contextlib import closing
from artifact_export import ArtifactService
from cloud_project_ops import CloudOps
def queue(root,scope,id,*,service=None):
 root=Path(root);service=service or ArtifactService(root);row=service.row(scope,id)
 if row["cloud_state"]=="verified":return service.view(scope,id)
 if row["cloud_state"] not in ("not_sent","auth_required","dot_queued"):raise ValueError("Предыдущая загрузка не подтверждена. Сначала проверьте её; повтор исключён.")
 service.check_current(row);raw,_,_=service.download(scope,id);sha=hashlib.sha256(raw).hexdigest()
 if sha!=row["sha256"]:raise ValueError("Файл изменился")
 opid="drive-"+hashlib.sha256((scope+":"+id+":"+sha).encode()).hexdigest()[:32]
 title=str(json.loads(row["spec"])["title"])[:140]+" (JARVIS "+id[-8:]+")"
 pid=scope.split(":",1)[1] if scope.startswith("project:") else "intake-"+row["source_id"]
 data={"kind":"save_artifact_drive","scope":scope,"artifact_id":id,"revision":row["revision"],"sha256":sha,"file_kind":row["kind"],"remote_title":title}
 # Mark pending before handing off. Repeating this exact button is idempotent.
 with closing(service.db()) as c:
  if c.execute("UPDATE artifact_exports SET cloud_state='dot_queued',error=NULL WHERE id=? AND sha256=? AND cloud_state IN ('not_sent','auth_required','dot_queued')",(id,sha)).rowcount!=1:raise ValueError("Состояние файла изменилось")
 q=CloudOps(root/"cloud-project-ops.sqlite")
 with closing(q.db()) as c:
  c.execute("BEGIN IMMEDIATE")
  try:
   prev=c.execute("SELECT ops,status FROM cloud_ops WHERE id=?",(opid,)).fetchone()
   ops=json.dumps([data],ensure_ascii=False,separators=(",",":"))
   if prev:
    if prev["ops"]!=ops:raise ValueError("Содержание запроса изменилось")
    if prev["status"] in ("blocked","uncertain"):raise ValueError("Предыдущий результат не подтверждён. Не создаю второй файл.")
   else:c.execute("INSERT INTO cloud_ops(id,project_id,project_name,body,ops,source,status,created,updated) VALUES(?,?,?,?,?,'owner_local_artifact','queued',?,?)",(opid,pid,title,"Сохранить утверждённый файл через Dot",ops,time.time(),time.time()))
   c.execute("COMMIT")
  except Exception:c.execute("ROLLBACK");raise
 return service.view(scope,id)
def op(root,id,token):
 q=CloudOps(Path(root)/"cloud-project-ops.sqlite")
 with closing(q.db()) as c:r=c.execute("SELECT ops FROM cloud_ops WHERE id=? AND token=? AND status='running' AND lease>? AND source='owner_local_artifact'",(id,token,time.time())).fetchone()
 if not r:raise ValueError("Нет действующего разрешения на загрузку")
 data=json.loads(r["ops"])
 if len(data)!=1 or data[0].get("kind")!="save_artifact_drive":raise ValueError("Некорректный тип")
 return data[0]
def prepare(root,id,token,*,service=None):
 root=Path(root);data=op(root,id,token);service=service or ArtifactService(root);r=service.row(data["scope"],data["artifact_id"])
 service.check_current(r)
 if r["state"]!="ready" or r["sha256"]!=data["sha256"] or r["revision"]!=data["revision"] or r["cloud_state"]!="dot_queued":raise ValueError("Редакция или состояние изменились")
 raw,mime,name=service.download(data["scope"],data["artifact_id"])
 if hashlib.sha256(raw).hexdigest()!=data["sha256"]:raise ValueError("Хэш изменился")
 return {"path":str(service.path_for(r)),"sha256":data["sha256"],"size":len(raw),"mime":mime,"kind":data["file_kind"],"title":data["remote_title"]}
def finish(root,id,token,state,message,remote_id=None,remote_url=None,*,service=None):
 root=Path(root);data=op(root,id,token);service=service or ArtifactService(root)
 if state not in ("done","blocked","uncertain") or not isinstance(message,str) or not 0<len(message)<=4000:raise ValueError("Некорректный результат")
 if state=="done":
  if not isinstance(remote_id,str) or not re.fullmatch(r"[A-Za-z0-9_-]{10,200}",remote_id):raise ValueError("Нужно подтверждение Google")
  kind="presentation" if data["file_kind"]=="pptx" else "document"
  expected="https://docs.google.com/"+kind+"/d/"+remote_id+"/edit"
  if remote_url!=expected:raise ValueError("Нужна ссылка на подтверждённый Google файл")
  cur=service.row(data["scope"],data["artifact_id"])
  if cur["sha256"]!=data["sha256"] or cur["revision"]!=data["revision"]:raise ValueError("Локальная редакция изменилась")
  with closing(service.db()) as c:
   if c.execute("UPDATE artifact_exports SET cloud_state='verified',remote_id=?,remote_url=?,error=NULL WHERE id=? AND sha256=? AND cloud_state='dot_queued'",(remote_id,remote_url,data["artifact_id"],data["sha256"])).rowcount!=1:
    if cur["cloud_state"]!="verified" or cur["remote_id"]!=remote_id:raise ValueError("Файл уже изменился")
 else:
  with closing(service.db()) as c:c.execute("UPDATE artifact_exports SET cloud_state='needs_check',error=? WHERE id=? AND sha256=? AND cloud_state='dot_queued'",(message[:250],data["artifact_id"],data["sha256"]))
 CloudOps(root/"cloud-project-ops.sqlite").ack(id,token,state,message)
 return {"ok":True}
