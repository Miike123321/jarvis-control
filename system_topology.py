"""Metadata-only live topology. No prompts, messages, tokens or project content."""
from pathlib import Path
from contextlib import closing
import sqlite3,stat,os,time,json,threading,subprocess,shlex
from setup_status import facts,find_cli,run_auth
from model_execution import metrics
LOCK=threading.Lock()
LIMITS={}
SOURCE_CHECKS={}
PROBE_LOCK=threading.Lock()
PROBE_LAST=0
PROBE_TTL=300
def qwen_status():
 try:
  from qwen_worker import health
  return health()
 except (ImportError,OSError,ValueError,TypeError):return {"worker_ready":False,"status":"offline","network_denied":False,"sources":{}}
def counts(root,name,table,column):
 try:
  p=Path(root)/name;st=p.lstat()
  if p.is_symlink() or not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077:return {}
  with closing(sqlite3.connect(p.resolve().as_uri()+"?mode=ro",uri=True,timeout=2)) as c:return {str(k):int(v) for k,v in c.execute(f"SELECT {column},count(*) FROM {table} GROUP BY {column}")}
 except (OSError,sqlite3.Error,ValueError):return {}
def check_limits():
 global LIMITS
 if not LOCK.acquire(blocking=False):return {"checking":True,**LIMITS}
 try:
  from project_intake_runner import provider_verified
  codex=bool(provider_verified("codex"))
  gemini=False;quota=None
  cli=find_cli("agy")
  if cli:
   auth=run_auth([cli,"login","--status"])
   gemini=bool(auth and auth.returncode==0 and "google oauth" in (auth.stdout+auth.stderr).lower())
   r=run_auth([cli,"usage","--json"])
   try:
    from gemini_quota import parse_usage
    quota=parse_usage(r.stdout)
   except (AttributeError,KeyError,ValueError,TypeError):pass
  quota=quota or {"ready":False,"remaining_pct":None,"source":"Antigravity CLI","group":"Gemini Models","window":"unknown","reset_at":None,"reserve_pct":30}
  quota={k:v for k,v in quota.items() if k!="fraction"}
  quota.update(ready=bool(gemini and quota["ready"]),authorized=gemini)
  LIMITS={"checked_at":time.time(),"codex":{"ready":codex},"gemini":quota}
  return LIMITS
 finally:LOCK.release()
def source_check(root,kind,project_id=None):
 from source_read_oauth import fetch_register,fetch_passport
 from project_portfolio import SHEET_ID,SHEET_RANGE
 root=Path(root);key=kind if kind=="sheets" else "docs:"+str(project_id)
 try:
  if kind=="sheets":result=fetch_register(root,SHEET_ID,sheet_range=SHEET_RANGE);n=len(result);unit="строк"
  elif kind=="docs":
   portfolio=json.loads((root/"project-portfolio.json").read_text());result=fetch_passport(root,portfolio,project_id);n=len(result["text"]);unit="символов"
  else:raise ValueError("Неизвестный источник")
  if not n:raise ValueError("Пустой источник")
  r={"status":"connected","checked_at":time.time(),"count":n,"unit":unit}
 except Exception:r={"status":"blocked","checked_at":time.time()}
 SOURCE_CHECKS[key]=r;return r
def schedule_health_checks(root):
 global PROBE_LAST
 if not PROBE_LOCK.acquire(blocking=False):return
 if time.time()-PROBE_LAST<PROBE_TTL:
  PROBE_LOCK.release();return
 PROBE_LAST=time.time()
 def work():
  try:
   try:check_limits()
   except Exception:pass
   try:
    from drive_oauth import status,check
    if status(root).get("status") in ("configured_unverified","connected"):check(root)
   except Exception:pass
   try:
    from source_read_oauth import status as read_status,passport_id
    if read_status(root,"sheets")=="configured_unverified":source_check(root,"sheets")
    if read_status(root,"docs")=="configured_unverified":
     portfolio=json.loads((Path(root)/"project-portfolio.json").read_text())
     for p in portfolio.get("projects",[]):
      try:passport_id(p.get("passport"))
      except ValueError:continue
      source_check(root,"docs",p.get("id"));break
   except Exception:pass
  finally:PROBE_LOCK.release()
 threading.Thread(target=work,daemon=True,name="jarvis-topology-probe").start()

def dc_status():
 try:
  p=subprocess.run(["/bin/ps","-axo","command="],capture_output=True,text=True,timeout=2,check=False)
  if p.returncode:return "unknown","Не удалось проверить локальный процесс"
  def is_remote(line):
   try:a=shlex.split(line)
   except ValueError:return False
   return bool(a and Path(a[0]).name=="node" and len(a)>=3 and "desktop-commander" in a[1].lower() and a[2]=="remote")
  found=any(is_remote(x) for x in p.stdout.splitlines())
  return ("ready","Локальный remote-процесс запущен; состояние серверной связи не подтверждено") if found else ("offline","Локальный remote-процесс не найден")
 except (OSError,subprocess.TimeoutExpired):return "unknown","Процесс не проверен"

def snapshot(root,*,ff=None,chrome=lambda:{},dify=lambda:{},facts_fn=facts,qwen_fn=qwen_status,metrics_fn=metrics,dc_fn=dc_status,link_fn=None):
 root=Path(root);f=facts_fn(root);q=qwen_fn();m=metrics_fn(root);ff=ff or {}
 if facts_fn is facts and qwen_fn is qwen_status and metrics_fn is metrics:schedule_health_checks(root)
 try:c=chrome()
 except Exception:c={}
 try:d=dify()
 except Exception:d={}
 nodes=[]
 def add(id,label,state,evidence,link=None):
  nodes.append({"id":id,"label":label,"state":state,"evidence":evidence,**({"link":link} if link else {})})
 def service(ok):return "online" if ok else "offline"
 add("control","Control","online","Локальный сервер ответил","#overview")
 add("gateway","Gateway",service(f.get("gateway")),"Loopback · 3 маршрута; каждый проверяется перед вызовом","#gateway")
 add("watch","Watch",service(f.get("watch")),str(f.get("allowed",0))+" разрешённых чатов; "+("доставка Пятницей подтверждена" if f.get("friday_watch") else "доставка не подтверждена"),"#watch")
 add("telegram","Пятница · Telegram",service(f.get("friday")),"Свежий heartbeat личного бота","#watch")
 worker=bool(q.get("worker_ready",q.get("ready")) and q.get("network_denied"))
 add("qwen","Qwen · общий worker","online" if worker else "partial" if f.get("local_model") else "offline",("Изоляция сети подтверждена; очередь "+str(q.get("queued",0))+"; выполнено "+str(q.get("done",0))) if worker else ("Локальная модель готова; общий worker пока не подтвердился" if f.get("local_model") else "Нет подтверждения готовности модели"),"#gateway")
 for name,label in (("codex","Codex"),("gemini","Gemini · Antigravity")):
  v=m.get(name,{})
  fresh=LIMITS.get("checked_at") and time.time()-LIMITS["checked_at"]<600
  limit=LIMITS.get(name,{}) if fresh else {}
  st="running" if v.get("running") else "online" if limit.get("ready") else "blocked" if fresh and not limit.get("ready") else "unknown"
  detail=str(v.get("completed",0))+" реальных завершённых вызовов за 24ч"
  if fresh and name=="gemini" and limit.get("remaining_pct") is not None:
   detail+=" · Antigravity "+("недельный лимит" if limit.get("window")=="weekly" else "лимит Gemini Models")+": осталось "+str(limit["remaining_pct"])+"%, резерв "+str(limit.get("reserve_pct",30))+"%"
   if limit.get("reset_at"):
    try:
     from datetime import datetime
     from zoneinfo import ZoneInfo
     detail+=" · сброс "+datetime.fromisoformat(limit["reset_at"]).astimezone(ZoneInfo("Europe/Kyiv")).strftime("%d.%m %H:%M")+" Киев"
    except (ValueError,TypeError):pass
  elif not fresh:detail+=" · текущий лимит не проверен"
  elif st=="blocked":detail+=" · резерв/авторизация не подтверждены"
  add(name,label,st,detail,"#gateway")
 intake=counts(root,"intake.sqlite","intake_runs","phase")
 try:
  from role_workflow import WorkflowStore
  db=root/"intake.sqlite";st=db.lstat()
  if db.is_symlink() or not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077:raise ValueError("private intake store required")
  cfg=WorkflowStore(db).info()["workflow"];rv=cfg["config"]["version"];enabled=sum(x["enabled"] for x in cfg["profiles"].values());total=len(cfg["profiles"])
  add("roles","Ролевой конвейер","running" if intake.get("running") else "ready" if enabled==total else "blocked","Версия "+str(rv)+", "+str(enabled)+"/"+str(total)+" ролей включены. "+str(sum(intake.values()))+" планов; запуск после утверждения.","#workflow")
 except (ImportError,OSError,ValueError,sqlite3.Error):add("roles","Ролевой конвейер","partial","Маршрут или профили не подтверждены","#workflow")
 try:
  from quality_review import Gate
  qs="ready" if callable(Gate) else "unknown"
 except ImportError:qs="unknown"
 add("quality","Независимый контроль",qs,"Gate доступен; проверка выполняется по задаче после подтверждения независимого провайдера.","#runs")
 from recovery_u import read_status as read_recovery
 u=read_recovery(root);us=u.get("summary",{});repairing=any(x.get("state")=="repairing" for x in u.get("incidents",[]))
 add("recovery-u","U · восстановление","running" if repairing and u.get("state")=="online" else "online" if u.get("state")=="online" and u.get("enabled") else "ready" if u.get("state")=="online" else "unknown","Инциденты: "+str(us.get("active",0))+" активных, "+str(us.get("blocked",0))+" требуют решения. Подтверждение после проверки.","#workflow")

 ops=counts(root,"cloud-project-ops.sqlite","cloud_ops","status")
 from dot_work_status import read as dot_status
 dw=dot_status(root);dot_active=max(int(ops.get("running",0)),dw["active"])
 dot_known=dw["known"] or bool(ops.get("running",0))
 dot_label="Dot: "+str(dot_active)+" в работе" if dot_known else "Dot: нет свежего статуса прямой работы"
 if dw["tasks"]:dot_label+=" · "+", ".join(dw["tasks"])[:150]
 add("dot","Dot · облачные источники","running" if dot_active else "ready" if dot_known else "unknown",""+dot_label+"; очередь: "+str(ops.get("queued",0))+" ждёт, "+str(ops.get("done",0))+" завершено","#runs")
 ds=f.get("drive","unknown")
 add("drive","Google Drive · сохранение","online" if ds=="connected" else "unknown" if ds=="configured_unverified" else "blocked" if ds=="blocked" else "offline","Только файлы приложения (drive.file); чтение источников отдельно","#overview")
 from recovery_u import freefall_permissions
 fp=freefall_permissions() if ff.get("online") else None
 add("freefall","Freefall","blocked" if ff.get("online") and fp is False else "ready" if ff.get("online") and fp is None else service(ff.get("online")),"macOS: требуется доступ к экрану и универсальный доступ" if fp is False else "Сокет ответил, разрешения подтверждены" if fp is True else "Сокет ответил, доступ не подтверждён" if ff.get("online") else "Установлен, но сокет не отвечает" if ff.get("installed") else "Не установлен","#deck")
 dc,detail=dc_fn();add("desktop-commander","Desktop Commander",dc,detail,"#deck")
 add("chrome","Chrome CDP",service(c.get("online")),"Локальная проверка состояния браузера","#deck")
 add("dify","Dify · optional","online" if d.get("reachable") else "optional","Отдельный диагностический сервис, не требуется конвейеру","#dify")
 try:
  from harness_recovery import snapshot as harness_snapshot
  h=harness_snapshot(root);e=h.get("efficiency",{})
 except (ImportError,OSError,ValueError,sqlite3.Error):h={};e={}
 add("efficiency","Эффективность","online" if e.get("mode") else "partial",("Автоанализ: "+str(e.get("shown_terminal_tasks",0))+" задач; "+str(len(e.get("recommendations",[])))+" рекомендаций, без вызовов моделей") if e.get("mode") else "Измеренные вызовы; экономия не прогнозируется как факт","#runs")
 try:
  from source_read_oauth import status as read_status
  for k,l in (("sheets","Google Sheets · чтение"),("docs","Google Docs · паспорт")):
   st=read_status(root,k);proof=SOURCE_CHECKS.get(k) if k=="sheets" else next((v for id,v in reversed(list(SOURCE_CHECKS.items())) if id.startswith("docs:")),None)
   ok=bool(st=="configured_unverified" and proof and proof.get("status")=="connected" and time.time()-proof.get("checked_at",0)<600)
   add(k,l,"online" if ok else "blocked" if st=="blocked" or (proof and proof.get("status")=="blocked" and time.time()-proof.get("checked_at",0)<600) else "unknown" if st=="configured_unverified" else "offline",("Чтение подтверждено: "+str(proof["count"])+" "+proof["unit"]) if ok else "Отдельное разрешение чтения; проверяется по кнопке","#overview")
 except (ImportError,OSError,ValueError):pass
 byid={x["id"]:x for x in nodes}
 edges=[]
 try:
  from qwen_link_probe import status as link_status
  proof=link_fn(root) if link_fn is not None else link_status(root) if facts_fn is facts and qwen_fn is qwen_status and metrics_fn is metrics else {"current":False,"routes":{},"status":"unknown"}
 except Exception:proof={"current":False,"routes":{},"status":"unknown"}
 def route_ready(a,b):
  # A defined route is not proof that a task traversed it.
  states={byid[a]["state"],byid[b]["state"]}
  for st in ("blocked","offline","unknown","partial","optional"):
   if st in states:return "unknown" if st=="partial" else st
  return "ready"
 def edge(a,b,kind,label,state=None):
  if a in byid and b in byid:edges.append({"from":a,"to":b,"kind":kind,"label":label,"state":state or route_ready(a,b)})
 for a in ("control","gateway","telegram","watch"):
  n={"control":"offline","gateway":"gateway","telegram":"telegram","watch":"watch"}[a];src=q.get("sources",{}).get(n,{})
  # A current-generation adapter proof is stronger than worker counters.
  status=proof.get("routes",{}).get(n,"pending") if proof.get("current") else "pending"
  st="running" if worker and src.get("inflight") else "online" if worker and status=="passed" else "blocked" if worker and status=="failed" else route_ready(a,"qwen")
  note=("Контрольная задача текущего процесса прошла; выполнено "+str(src.get("done",0))) if worker and status=="passed" else "Контрольная задача не прошла; U выполнит ограниченный повтор" if status=="failed" else "Маршрут общего worker; ждёт текущую контрольную задачу"
  edge(a,"qwen","local",note,st)
 for name in ("codex","gemini"):
  edge("gateway",name,"subscription","Подписочный маршрут; проверены вход и доступный резерв",route_ready("gateway",name) if byid[name]["state"]!="online" else "online" if byid["gateway"]["state"]=="online" else route_ready("gateway",name))
  edge("roles",name,"author","Роль настроена; выполняется после утверждения и проверки резерва")
  edge(name,"quality","review","Независимая проверка по задаче; доступ должен быть подтверждён")
 edge("control","roles","queue","Конвейер проверяет версии ролей; реальный запуск по утверждённому плану")
 uc=next((x for x in u.get("incidents",[]) if x.get("service")=="control"),{})
 edge("recovery-u","control","health","U проверяет HTTP и при сбоях запускает безопасное восстановление","online" if u.get("state")=="online" and u.get("enabled") and uc.get("state") in ("healthy","recovered") else "running" if uc.get("state")=="repairing" else route_ready("recovery-u","control"))
 edge("control","dot","queue","Локальная очередь облачных действий; Dot подтверждает выполнение", "running" if ops.get("running") else "ready" if dot_known else "unknown")
 for name in ("drive","sheets","docs","freefall","chrome","desktop-commander","dify"):
  edge("control",name,"integration","Изолированное подключение",byid.get(name,{}).get("state","unknown"))
 edge("roles","efficiency","measurement","Автоанализ завершённых задач; выполняется по журналу")
 from plugin_inventory import snapshot as plugin_snapshot
 local=max(int(h.get("counts",{}).get("running",0)),sum(int(x.get("running",0)) for x in m.values())+int(bool(q.get("busy"))))
 return {"link_proof":{"current":bool(proof.get("current")),"status":proof.get("status"),"routes":proof.get("routes",{}),"checked_at":proof.get("checked_at")},"health_checks":{"pending":PROBE_LOCK.locked(),"started_at":PROBE_LAST or None},"work":{"local_running":local,"local_queued":int(h.get("counts",{}).get("queued",0)),"dot_running":dot_active,"dot_known":dot_known,"dot_tasks":dw["tasks"]},"checked_at":time.time(),"nodes":nodes,"edges":edges,"catalogs":plugin_snapshot(root),"limits":LIMITS,"qwen":{k:q.get(k) for k in ("ready","worker_ready","status","network_denied","queued","busy","done","blocked","sources")},"models":m,"intake":intake,"cloud_queue":ops,"source_checks":SOURCE_CHECKS}
