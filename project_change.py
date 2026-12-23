"""Owner confirmation of exact reviewed project text or diagram, applied only by Dot."""
import json,hashlib,time,re,sqlite3,stat,os
from pathlib import Path
from contextlib import closing
from urllib.parse import urlparse,urlunparse
from cloud_project_ops import CloudOps,iid
from project_chat import ProjectChat
import project_bundle
def canon_board(url):
 try:
  p=urlparse(url)
  if p.scheme!="https" or p.netloc!="miro.com" or not re.fullmatch(r"/app/board/[A-Za-z0-9_=-]{8,150}/?",p.path):return None
  return urlunparse(("https","miro.com",p.path.rstrip("/")+"/","","",""))
 except (TypeError,ValueError):return None
def project(root,pid):
 iid(pid);p=Path(root)/"project-portfolio.json";st=p.lstat()
 if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077:raise ValueError("Нужен приватный срез реестра")
 r=next((x for x in json.loads(p.read_text()).get("projects",[]) if x.get("id")==pid),None)
 if not r:raise ValueError("Проект не найден")
 return r
def targets(root,pid,*,loader=project_bundle.load):
 item=project(root,pid);url=item.get("passport","")
 passport=url if isinstance(url,str) and re.match(r"^https://docs\.google\.com/document/d/[A-Za-z0-9_-]{10,200}(?:/|$)",url) else None
 boards={}
 try:
  b=loader(pid)
  for blocks in b.get("sections",{}).values():
   for block in blocks if isinstance(blocks,list) else []:
    for e in (block.get("links",[])+block.get("slides",[])) if isinstance(block,dict) else []:
     if isinstance(e,dict):
      v=canon_board(e.get("url"))
      if v:boards.setdefault(v,str(e.get("label") or e.get("title") or "Доска проекта")[:120])
 except (OSError,ValueError,TypeError):pass
 return {"passport":passport,"boards":[{"url":v,"label":label} for v,label in boards.items()]}
def reviewed(root,pid,mid):
 iid(pid);iid(mid);p=Path(root)/"pm-decisions.sqlite"
 with closing(sqlite3.connect(p.resolve().as_uri()+"?mode=ro",uri=True)) as c:
  c.row_factory=sqlite3.Row;r=c.execute("SELECT body,answer,artifact,quality,status FROM project_chat WHERE id=? AND project_id=?",(mid,pid)).fetchone()
 if not r or r["status"]!="done" or not r["quality"] or json.loads(r["quality"]).get("status")!="passed":raise ValueError("Нужен результат независимого контроля")
 return dict(r)
def hash_obj(v):return hashlib.sha256(json.dumps(v,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()).hexdigest()
def payload(root,pid,mid,kind,target,section="",*,target_fn=targets):
 t=target_fn(root,pid);r=reviewed(root,pid,mid);service=ProjectChat(Path(root)/"pm-decisions.sqlite",Path(root)/"project-chat-queue.sqlite")
 if kind=="append_passport":
  if target!=t["passport"] or not isinstance(section,str) or not 1<=len(section.strip())<=160:raise ValueError("Выберите паспорт проекта и укажите точный раздел")
  if r["artifact"] or not isinstance(r["answer"],str) or not 1<=len(r["answer"])<=7000:raise ValueError("Нужен проверенный текст, не артефакт")
  return {"kind":kind,"project_id":pid,"message_id":mid,"target":target,"section":section.strip(),"content_hash":hash_obj(r["answer"])},r["answer"]
 if kind=="create_miro_diagram":
  if target not in {b["url"] for b in t["boards"]}:raise ValueError("Выберите ранее подтверждённую доску проекта")
  a=json.loads(r["artifact"] or "{}")
  if a.get("kind")!="diagram":raise ValueError("Нужен проверенный черновик схемы")
  draft=service.get_diagram(pid,a["id"])
  if draft["revision"]!=a["revision"]:raise ValueError("Редакция схемы изменилась; нужна новая проверка")
  return {"kind":kind,"project_id":pid,"message_id":mid,"target":target,"diagram_id":a["id"],"revision":a["revision"],"content_hash":hash_obj(draft["graph"])},draft["graph"]
 raise ValueError("Неизвестное действие")
def queue(root,pid,mid,kind,target,section="",*,target_fn=targets):
 data,_=payload(root,pid,mid,kind,target,section,target_fn=target_fn);name=project(root,pid)["name"];id="change-"+hash_obj(data)[:32];q=CloudOps(Path(root)/"cloud-project-ops.sqlite")
 body="Добавить проверенный текст в паспорт" if kind=="append_passport" else "Создать новую копию проверенной схемы в Miro"
 ops=json.dumps([data],ensure_ascii=False,separators=(",",":"))
 with closing(q.db()) as c:
  c.execute("BEGIN IMMEDIATE")
  try:
   c.execute("INSERT OR IGNORE INTO cloud_ops(id,project_id,project_name,body,ops,source,status,created,updated) VALUES(?,?,?,?,?,'owner_local_change','queued',?,?)",(id,pid,str(name)[:180],body,ops,time.time(),time.time()))
   c.execute("COMMIT")
  except Exception:c.execute("ROLLBACK");raise
 return {"id":id,"status":"queued"}
def prepare(root,id,token,*,target_fn=targets):
 q=CloudOps(Path(root)/"cloud-project-ops.sqlite")
 with closing(q.db()) as c:r=c.execute("SELECT ops,checkpoint FROM cloud_ops WHERE id=? AND token=? AND status='running' AND lease>? AND source='owner_local_change'",(id,token,time.time())).fetchone()
 if not r:raise ValueError("Нет действующего подтверждения")
 data=json.loads(r["ops"]);assert len(data)==1;old=data[0]
 new,content=payload(root,old["project_id"],old["message_id"],old["kind"],old["target"],old.get("section",""),target_fn=target_fn)
 if old!=new:raise ValueError("Источник или редакция изменились")
 return {"operation":old,"approved_content":content,"checkpoint":json.loads(r["checkpoint"]) if r["checkpoint"] else {}}
