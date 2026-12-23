"""U: bounded, local-only recovery. Never execute user/model-supplied commands."""
import argparse,fcntl,json,os,plistlib,re,sqlite3,stat,subprocess,tempfile,time,urllib.request
from pathlib import Path
from contextlib import closing
INTERVAL=30
LABELS={"control":"local.jarvis.control","gateway":"com.jarvis.gateway","watch":"com.jarvis.watch","friday":"com.jarvis.friday-chat","delivery":"com.jarvis.friday-watch","qwen":"com.jarvis.qwen-worker","desktop-commander":"local.jarvis.desktop-commander","freefall":"local.jarvis.freefall-login"}
NAMES={"control":"Control","gateway":"Gateway","watch":"Watch","friday":"Пятница · Telegram","delivery":"Доставка Watch","qwen":"Qwen","desktop-commander":"Desktop Commander","freefall":"Freefall","chrome":"Chrome CDP","dify":"Dify","google":"Google OAuth","quota":"Резервы моделей","qwen-links":"Qwen · связи при запуске"}
BACKOFF=(60,300,1200)
RESTARTABLE_RUNNING={"control","gateway","watch","friday","delivery","qwen"}
DBS=(("project-chat-queue.sqlite","tasks","state"),("intake.sqlite","intake_runs","phase"),("artifact-exports.sqlite","tasks","state"),("model-execution.sqlite","jobs","state"),("gateway.sqlite","gateway_requests","status"),("friday-offline.sqlite","messages","status"),("cloud-project-ops.sqlite","cloud_ops","status"),("state.sqlite","remote_tasks","status"))
def private(path,kind):
 st=Path(path).lstat()
 if Path(path).is_symlink() or not kind(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077:raise PermissionError("private state required")
def initial():return {"state":"unknown","checked_at":None,"enabled":False,"incidents":[],"actions":[],"summary":{"active":0,"blocked":0,"recovered":0}}
def load(root):
 p=Path(root)/"recovery-u.json";private(p,stat.S_ISREG)
 if p.stat().st_size>128000:raise ValueError("oversized recovery state")
 v=json.loads(p.read_text())
 if not isinstance(v,dict) or not isinstance(v.get("incidents"),list) or not isinstance(v.get("actions"),list):raise ValueError("invalid recovery state")
 return v
def read_status(root,now=None):
 try:v=load(root);now=time.time() if now is None else now
 except (OSError,ValueError,TypeError):return initial()
 if not isinstance(v.get("checked_at"),(int,float)) or now-v["checked_at"]>INTERVAL*4 or v["checked_at"]>now+5:v["state"]="unknown";v["enabled"]=False
 v["request"]=request_status(root)
 return v
def save(root,v):
 root=Path(root);private(root,stat.S_ISDIR);dest=root/"recovery-u.json"
 if os.path.lexists(dest):private(dest,stat.S_ISREG)
 fd,tmp=tempfile.mkstemp(prefix=".recovery-u-",dir=root)
 try:
  with os.fdopen(fd,"w") as f:json.dump(v,f,ensure_ascii=False);f.flush();os.fsync(f.fileno())
  os.replace(tmp,dest)
 finally:
  if os.path.exists(tmp):os.unlink(tmp)
class RequestConflict(ValueError):pass
def _request_read(root):
 p=Path(root)/"recovery-u-request.json"
 if not os.path.lexists(p):return {"recent":[],"request":None}
 private(p,stat.S_ISREG)
 if p.stat().st_size>16000:raise ValueError("Invalid U request state")
 return json.loads(p.read_text())
def _request_write(root,state):
 dest=Path(root)/"recovery-u-request.json"
 if os.path.lexists(dest):private(dest,stat.S_ISREG)
 fd,tmp=tempfile.mkstemp(prefix=".u-request-",dir=root)
 try:
  with os.fdopen(fd,"w") as f:json.dump(state,f);f.flush();os.fsync(f.fileno())
  os.replace(tmp,dest)
 finally:
  if os.path.exists(tmp):os.unlink(tmp)
def _request_locked(root,fn):
 root=Path(root);private(root,stat.S_ISDIR)
 p=root/"recovery-u-request.lock";fd=os.open(p,os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
 try:
  private(p,stat.S_ISREG);fcntl.flock(fd,fcntl.LOCK_EX);return fn(root,_request_read(root))
 finally:os.close(fd)
def request_status(root):
 try:
  d=_request_read(root).get("request")
  return {k:d.get(k) for k in ("id","service","action","state","requested_at","result")} if isinstance(d,dict) else None
 except (OSError,ValueError,TypeError):return None
def queue_request(root,data,now=None):
 now=time.time() if now is None else now
 if not isinstance(data,dict) or set(data)!={"id","service","action"} or not isinstance(data["id"],str) or not re.fullmatch(r"[a-f0-9-]{36}",data["id"]) or data["service"] not in NAMES or data["action"] not in ("check","retry"):raise ValueError("Некорректное действие U")
 status=read_status(root,now)
 if status["state"]!="online":raise RequestConflict("U не отвечает; проверьте сервис")
 incident=next((i for i in status["incidents"] if i.get("service")==data["service"]),None)
 if not incident:raise ValueError("Инцидент не найден")
 if data["action"]=="retry":
  if data["service"] not in LABELS or not incident.get("manual_retry") or incident.get("state") not in ("blocked","failed"):raise RequestConflict("Не требуется или невозможно безопасное восстановление")
  if os.path.lexists(Path(root)/"recovery-u.pause") or (incident.get("next_retry") or 0)>now:raise RequestConflict("U на паузе или действует интервал ожидания")
 def enqueue(r,state):
  old=state.get("request")
  if data["id"] in state.get("recent",[]):raise RequestConflict("Запрос уже принят")
  if old and old.get("state") in ("queued","running"):raise RequestConflict("U уже выполняет запрос")
  req={**data,"state":"queued","requested_at":now,"result":"Запрос принят; ожидаем фактической проверки"}
  state["recent"]=(state.get("recent",[])+[data["id"]])[-100:];state["request"]=req;_request_write(r,state);return req
 return _request_locked(root,enqueue)
def claim_request(root,now=None):
 now=time.time() if now is None else now
 def claim(r,state):
  req=state.get("request")
  if not req:return None
  if req["state"]=="running" or req["state"]=="queued" and now-req["requested_at"]>120:
   req.update(state="done",result="Запрос прерван или истёк; проверьте и отправьте новый");_request_write(r,state);return None
  if req["state"]!="queued":return None
  req.update(state="running");_request_write(r,state);return dict(req)
 return _request_locked(root,claim)
def finish_request(root,req,result):
 def finish(r,state):
  cur=state.get("request")
  if cur and cur.get("id")==req["id"] and cur.get("state")=="running":
   cur.update(state="done",result=result);_request_write(r,state)
 return _request_locked(root,finish)

def query_active(root,pending=True):
 """Conservative: unknown active state means no restart. No task content read."""
 try:
  for name,table,col in DBS:
   p=Path(root)/name
   if not p.exists():return None
   private(p,stat.S_ISREG)
   with closing(sqlite3.connect(p.resolve().as_uri()+"?mode=ro",uri=True,timeout=1)) as c:
    states=("running","active","executing","thinking")
    if pending and name not in ("cloud-project-ops.sqlite","state.sqlite"):states+=("queued","pending")
    marks=",".join("?" for _ in states)
    if c.execute(f'SELECT 1 FROM "{table}" WHERE "{col}" IN ({marks}) LIMIT 1',states).fetchone():return True
  return False
 except (OSError,ValueError,sqlite3.Error):return None
def get_json(port,path):
 try:
  # no proxy, no redirects, exact loopback path and bounded body
  import http.client
  c=http.client.HTTPConnection("127.0.0.1",port,timeout=2)
  try:
   c.request("GET",path);r=c.getresponse()
   if r.status!=200:return None
   raw=r.read(200000)
   return json.loads(raw)
  finally:c.close()
 except Exception:return None
def command(args,timeout=5):
 try:return subprocess.run(args,capture_output=True,text=True,timeout=timeout,check=False)
 except (OSError,subprocess.TimeoutExpired):return None
def launch_state(service):
 label=LABELS.get(service)
 if not label:return "unknown"
 p=Path.home()/"Library/LaunchAgents"/(label+".plist")
 try:
  st=p.lstat()
  if p.is_symlink() or not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o022:return "unknown"
  with p.open("rb") as f:v=plistlib.load(f)
  if v.get("Label")!=label:return "unknown"
 except (OSError,ValueError,plistlib.InvalidFileException):return "not_installed"
 r=command(["/bin/launchctl","print",f"gui/{os.getuid()}/{label}"])
 if not r or r.returncode:return "not_loaded"
 return "running" if re.search(r"(?m)^\s*pid = [1-9][0-9]*\s*$",r.stdout) else "loaded"
def process(fragment):
 r=command(["/bin/ps","-axo","comm="])
 if not r or r.returncode:return None
 return any(fragment in line.lower() for line in r.stdout.splitlines())
def ff_health():
 try:
  from ff_control import call,ports
 except Exception:return False
 for n in ports:
  try:
   if isinstance(call(n,"tasks"),list):return True
  except (OSError,ValueError,KeyError,NameError):pass
 return False
def freefall_permissions():
 # This is the app's own preflight; terminal grants prove nothing.
 p=Path.home()/"Library/Application Support/Freefall/readiness.json"
 try:
  private(p,stat.S_ISREG)
  if p.stat().st_size>16000:return None
  d=json.loads(p.read_text())
  if d.get("app_path")!=str(Path.home()/"Applications/JARVIS/Freefall JARVIS.app"):return None
  if type(d.get("accessibility")) is not bool or type(d.get("screen_recording")) is not bool:return None
  return bool(d["accessibility"] and (d["screen_recording"] or d.get("screen_frames_seen") is True))
 except (OSError,ValueError,TypeError):return None

def probe(root):
 try:
  from setup_status import facts,metadata
  f=facts(root)
 except Exception:f={}
 try:
  from qwen_worker import health
  q=health()
 except Exception:q={}
 control=get_json(8765,"/api/health");ff=get_json(8765,"/api/freefall");ff_proc=process("/freefall")
 try:
  from system_topology import dc_status
  dc_state,_=dc_status()
  dc=True if dc_state=="ready" else False if dc_state=="offline" else None
 except Exception:dc=None
 ff_online=bool((ff and ff.get("online")) or ff_health());ff_perms=freefall_permissions() if ff_online else None
 out={"control":("healthy" if isinstance(control,dict) and "score" in control and "sessions_scored" in control else "unknown" if control is not None else "failed","Локальный HTTP"),
      "gateway":("healthy" if f.get("gateway") else "optional" if f.get("watch_enabled") is False else "failed","Loopback Gateway; пауза учитывается"),
      "watch":("healthy" if f.get("watch") else "optional" if f.get("watch_enabled") is False else "failed","Heartbeat Watch"),
      "friday":("healthy" if f.get("friday") else "failed","Heartbeat Пятницы"),
      "delivery":("healthy" if f.get("friday_watch") else "optional" if f.get("watch_enabled") is False else "failed","Heartbeat доставки"),
      "qwen":("healthy" if q.get("worker_ready") and q.get("network_denied") else "unknown" if q.get("busy") else "failed","Локальный worker, без запуска модели"),
      "freefall":("blocked" if ff_online and ff_perms is False else "healthy" if ff_online and ff_perms is True else "unknown" if ff_online else "failed" if ff_proc is False else "unknown","Требуется дать Freefall доступ к экрану и универсальный доступ" if ff_online and ff_perms is False else "Штатный сокет и preflight разрешений; процесс без ответа не дублируем"),
      "desktop-commander":("ready" if dc is True else "failed" if dc is False else "unknown","Локальный процесс; облачная связь не подтверждается"),
      "chrome":("optional","CDP по запросу; Chrome не открывается автоматически"),
      "dify":("optional","Необязательный отдельный сервис"),
      "google":("blocked" if f.get("drive")=="blocked" else "ready" if f.get("drive")=="connected" else "unknown","OAuth проверяется пользователем; U не расширяет доступ"),
      "quota":("unknown","Резервы проверяются отдельно; U не тратит квоту")}
 if not f:out.update({k:("unknown","Нет подтверждения локального состояния") for k in ("gateway","watch","friday","delivery")})
 # Consume actual local topology metadata, never call paid models or override quota.
 top=get_json(8765,"/api/system/topology")
 if isinstance(top,dict):
  limits=top.get("limits") or {};gm=limits.get("gemini") or {}
  pct=gm.get("remaining_pct");reserve=gm.get("reserve_pct",30);last=limits.get("checked_at")
  if isinstance(last,(int,float)) and 0<=time.time()-last<600:
   if gm.get("authorized") is False:
    out["quota"]=("blocked","Gemini / Antigravity: Google OAuth не подтверждён, нужен вход владельца")
   elif isinstance(pct,(int,float)) and isinstance(reserve,(int,float)) and pct<reserve:
    out["quota"]=("limited",f"Gemini / Antigravity: осталось {pct}%, защитный резерв {reserve}%; три связи ждут восстановления лимита, U проверяет автоматически")
   elif gm.get("ready"):
    out["quota"]=("healthy",f"Gemini / Antigravity: резерв {pct}% достаточен, подписочный маршрут доступен")
  dy=next((x for x in top.get("nodes",[]) if x.get("id")=="dify"),{})
  if dy.get("state")=="online":out["dify"]=("healthy","Необязательный сервис отвечает")
  else:out["dify"]=("optional","Dify не требуется ни одной обязательной цепочке; не восстанавливаем ненужный сервис")
 try:
  from qwen_link_probe import status as link_status
  link=link_status(root);passed=sum(x=="passed" for x in link["routes"].values())
  state="healthy" if link["current"] and link["status"]=="passed" else "blocked" if link["current"] and link["status"]=="failed" and link["attempts"]>=2 else "unknown"
  out["qwen-links"]=(state,str(passed)+"/4 локальных связей; проверки только на текущем worker, без API")
 except Exception:out["qwen-links"]=("unknown","Проверка маршрутов ещё не подтверждена")
 return out,q
def restart(service,state):
 if service not in LABELS or state not in ("running","loaded"):return False
 args=["/bin/launchctl","kickstart"]
 if state=="running":
  if service not in RESTARTABLE_RUNNING:return False
  args.append("-k")
 args.append(f"gui/{os.getuid()}/{LABELS[service]}")
 r=command(args,10);return bool(r and r.returncode==0)
def cycle(root,prior=None,*,now=None,observe=probe,launch=launch_state,active=query_active,repair=restart,dry=False,manual=None):
 now=time.time() if now is None else now
 try: prior=load(root) if prior is None else prior
 except (OSError,ValueError,TypeError):prior=initial()
 old={x.get("service"):x for x in prior.get("incidents",[]) if isinstance(x,dict)}
 actions=list(prior.get("actions",[]))[-49:];items=[]
 obs,q=observe(root);performed=False
 paused=os.path.lexists(Path(root)/"recovery-u.pause")
 for svc,(state,reason) in obs.items():
  p=old.get(svc,{})
  requested=bool(manual and manual.get("service")==svc and manual.get("action")=="retry" and p.get("state") in ("blocked","failed") and svc in LABELS)
  failures=0 if state!="failed" else int(p.get("failures",0))+1
  attempts=int(p.get("attempts",0));next_retry=p.get("next_retry")
  item={"service":svc,"label":NAMES[svc],"state":"healthy","reason":reason,"failures":failures,"attempts":attempts,"next_retry":next_retry,"updated_at":now,"requires_user":False}
  if state in ("healthy","ready"):
   item.update(state="recovered" if attempts else "healthy",attempts=0,next_retry=None)
   if attempts:
    actions.append({"service":svc,"action":"Повторная проверка","result":"Работа подтверждена" if state=="healthy" else "Локальный процесс подтверждён; связь не проверена","at":now})
  elif state in ("optional","unknown","blocked","limited"):
   item.update(state="deferred" if state in ("optional","unknown","limited") else "blocked",reason=reason,requires_user=state=="blocked")
  else:
   item["manual_retry"]=svc in LABELS and failures>=3
   item.update(state="observing",reason=reason+"; подтверждение "+str(failures)+"/3")
   if failures>=3:
    ls=launch(svc)
    if (svc not in RESTARTABLE_RUNNING and ls=="running") or ls not in ("running","loaded"):
     item.update(state="blocked",reason="Процесс запущен без подтверждённой связи или служба не загружена; безопасный перезапуск не разрешён",requires_user=True)
    elif active(root,pending=svc!="control") is not False or q.get("busy") or q.get("queued"):
     item.update(state="deferred",reason="Активная/ожидающая работа или состояние неизвестно; U не прерывает")
    elif attempts>=len(BACKOFF) and not requested:
     item.update(state="blocked",reason="Лимит безопасных попыток исчерпан",requires_user=True)
    elif next_retry and now<next_retry:
     item.update(state="deferred",reason="Пауза до следующей безопасной проверки")
    elif paused:
     item.update(state="deferred",reason="U на паузе для обслуживания")
    elif performed or (manual and manual.get("action")=="retry" and not requested):
     item.update(state="deferred",reason="Одна восстановительная операция за цикл")
    else:
     if dry:item.update(state="deferred",reason="Dry-run: допустим штатный запуск")
     else:
      # Recheck activity and health immediately before the fixed action.
      current,qq=observe(root)
      if os.path.lexists(Path(root)/"recovery-u.pause") or current.get(svc,(None,None))[0]!="failed" or launch(svc)!=ls or active(root,pending=svc!="control") is not False or qq.get("busy") or qq.get("queued"):
       item.update(state="deferred",reason="Состояние изменилось; действие отменено")
      else:
       performed=True;attempts+=1;ok=repair(svc,ls);item.update(state="repairing" if ok else "failed",reason="Штатный launchctl запуск; результат проверяется следующим циклом",attempts=attempts,next_retry=now+BACKOFF[min(attempts-1,len(BACKOFF)-1)]);actions.append({"service":svc,"action":"Штатный запуск службы","result":"Команда принята; требует проверки" if ok else "Запуск не подтверждён","at":now})
  if item.get("manual_retry") and item["state"]=="blocked" and not (svc in LABELS and launch(svc) in (("running","loaded") if svc in RESTARTABLE_RUNNING else ("loaded",))):item["manual_retry"]=False
  items.append(item)
 return {"state":"online","checked_at":now,"enabled":not dry and not paused,"incidents":items,"actions":actions[-50:],"summary":{"active":sum(i["state"] in ("observing","repairing","failed") for i in items),"blocked":sum(i["state"]=="blocked" for i in items),"recovered":sum(i["state"]=="recovered" for i in items)}}
def fresh_external_metadata(req):
 """Only explicit fixed local read probes; never launch sign-in, paid models or writes."""
 if not req or req.get("action")!="check":return
 svc=req.get("service")
 path={"/quota":"/api/system/limits","/google":"/api/artifacts/drive-check"}.get("/"+str(svc))
 if not path:return
 import http.client
 c=http.client.HTTPConnection("127.0.0.1",8765,timeout=35)
 try:
  c.request("POST",path,body="{}",headers={"Content-Type":"application/json","Origin":"http://127.0.0.1:8765"})
  r=c.getresponse();r.read(200000)
 except OSError:pass
 finally:c.close()
def main():
 a=argparse.ArgumentParser();a.add_argument("--root",required=True);a.add_argument("--once",action="store_true");a.add_argument("--dry-run",action="store_true");args=a.parse_args();root=Path(args.root).resolve()
 private(root,stat.S_ISDIR)
 if args.dry_run:print(json.dumps(cycle(root,dry=True),ensure_ascii=False));return
 fd=os.open(root/"recovery-u.lock",os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
 try:
  private(root/"recovery-u.lock",stat.S_ISREG);fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
  while True:
   if not os.path.lexists(root/"recovery-u.pause"):
    try:
     from qwen_link_probe import maybe_probe
     maybe_probe(root)
    except Exception:pass
   req=claim_request(root)
   fresh_external_metadata(req)
   result=cycle(root,manual=req)
   save(root,result)
   if req:
    i=next((x for x in result["incidents"] if x["service"]==req["service"]),None)
    finish_request(root,req,("Проверка: "+i["reason"]) if i else "Нет подтверждения состояния")
   if args.once:break
   for _ in range(INTERVAL):
    pending=request_status(root)
    if pending and pending.get("state")=="queued":break
    time.sleep(1)
 finally:os.close(fd)
if __name__=="__main__":main()
