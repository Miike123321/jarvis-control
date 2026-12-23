"""Boot-only, owner-local Qwen link canary. Proof contains metadata, never payloads."""
from pathlib import Path
import os,sys,stat,json,time,hashlib,tempfile,subprocess,re,fcntl,signal,threading
from qwen_worker import health
ROUTES=("gateway","offline","telegram","watch")
COOLDOWN=30
MAX_ATTEMPTS=2
SCHEMA=1
_LOCK=threading.Lock()
_last_launch=0
_proc=None
def private(path,kind):
 st=Path(path).lstat()
 if not kind(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077:raise PermissionError("private proof required")
 return st
def directory(root):
 p=Path(root)/"qwen-link-probe";p.mkdir(mode=0o700,exist_ok=True);private(p,stat.S_ISDIR);return p
def generation():
 try:
  label=f"gui/{os.getuid()}/com.jarvis.qwen-worker"
  r=subprocess.run(["/bin/launchctl","print",label],text=True,capture_output=True,timeout=2)
  m=re.search(r"(?m)^\s*pid = (\d+)\s*$",r.stdout)
  if r.returncode or not m:return None
  pid=m.group(1)
  r=subprocess.run(["/bin/ps","-axo","pid=,ppid=,lstart=,comm="],text=True,capture_output=True,timeout=2)
  if r.returncode:return None
  rows=[x.split(None,7) for x in r.stdout.splitlines()]
  parent=[x[:7] for x in rows if len(x)>=8 and x[0]==pid]
  children=[x[:7] for x in rows if len(x)>=8 and x[1]==pid and "local-llm" in x[7] and "python" in x[7]]
  if len(parent)!=1 or len(children)!=1:return None
  return hashlib.sha256(json.dumps([parent,children],sort_keys=True).encode()).hexdigest()
 except (OSError,ValueError,subprocess.TimeoutExpired):return None
def fingerprint(root):
 root=Path(root);repo=root.parent/"jarvis-control";llm=root/"local-llm"
 files=[repo/n for n in ("qwen_worker.py","gateway_friday.py","offline_project.py","offline_infer.py","qwen_link_probe.py")]+[Path.home()/".jarvis-friday/friday.py",llm/"local_triage.py",llm/"model/config.json"]
 try:
  h=hashlib.sha256()
  for p in files:h.update(p.name.encode());h.update(hashlib.sha256(p.read_bytes()).digest())
  weights=sorted((llm/"model").glob("*.safetensors"))
  if not weights:return None
  for p in weights:
   st=p.stat();h.update(repr((p.name,st.st_size,st.st_mtime_ns)).encode())
  return h.hexdigest()
 except OSError:return None
def read(root):
 try:
  p=Path(root)/"qwen-link-probe/proof.json";private(p.parent,stat.S_ISDIR)
  if private(p,stat.S_ISREG).st_size>16000:return {}
  d=json.loads(p.read_text());return d if isinstance(d,dict) and d.get("schema")==SCHEMA else {}
 except (OSError,ValueError,TypeError):return {}
def save(root,d):
 p=directory(root);fd,tmp=tempfile.mkstemp(prefix=".proof-",dir=p)
 try:
  with os.fdopen(fd,"w") as f:json.dump(d,f,separators=(",",":"),allow_nan=False);f.flush();os.fsync(f.fileno())
  os.replace(tmp,p/"proof.json")
 finally:
  try:os.unlink(tmp)
  except FileNotFoundError:pass
def status(root,*,health_fn=health,generation_fn=generation,fingerprint_fn=fingerprint):
 h=health_fn();g=generation_fn();f=fingerprint_fn(root);d=read(root)
 current=bool(g and f and d.get("generation")==g and d.get("fingerprint")==f)
 valid=bool(current and h.get("worker_ready") and h.get("network_denied"))
 routes={k:d.get("routes",{}).get(k,"pending") if current else "pending" for k in ROUTES}
 return {"status":("passed" if valid and all(v=="passed" for v in routes.values()) else "offline" if not h.get("worker_ready") or not h.get("network_denied") else "pending" if not current else d.get("status","pending")),"current":valid,"generation":g,"fingerprint":f,"routes":routes,"checked_at":d.get("checked_at") if current else None,"previous_checked_at":d.get("checked_at"),"attempts":d.get("attempts",0) if current else 0,"retry_at":d.get("retry_at",0) if current else 0,"busy":bool(h.get("busy") or h.get("queued"))}
def adapters(root):
 # No session/Collector/Project DB calls: only stateless synthetic inference.
 root=Path(root)
 for p in (Path.home()/".jarvis-friday",root/"local-llm"):
  if str(p) not in sys.path:sys.path.append(str(p))
 import gateway_friday,offline_project
 import offline_infer  # ensure Control version wins before Friday's path insert
 import friday,local_triage
 return {
 "gateway":lambda:gateway_friday.run_local(root,[{"role":"user","content":"What is 8+9? Reply only the number."}]).get("response","").strip()=="17",
 "offline":lambda:offline_project.run_local(root,{"name":"SYNTHETIC TEST","registry_read_at":"test"},[],"Сколько будет 8+9? Только ответ числом.").strip()=="17",
 "telegram":lambda:friday.Brain().answer("Сколько будет 8+9? Только число.",[]).strip()=="17",
 "watch":lambda:local_triage.Triage().classify("Михаил, до завтра согласуй презентацию, сегодня ничего срочного.")[0]=="ROUTINE"}
def idle(h):return bool(h.get("worker_ready") and h.get("network_denied") and not h.get("busy") and not h.get("queued"))
def run(root,*,health_fn=health,generation_fn=generation,fingerprint_fn=fingerprint,adapters_fn=adapters,clock=time.time,per_route_timeout=18):
 p=directory(root)
 fd=os.open(p/"probe.lock",os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
 with os.fdopen(fd,"rb") as lock:
  private(p/"probe.lock",stat.S_ISREG)
  try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
  except BlockingIOError:return "busy"
  g=generation_fn();f=fingerprint_fn(root)
  if not g or not f or not idle(health_fn()):return "deferred"
  d=read(root)
  if d.get("generation")!=g or d.get("fingerprint")!=f:d={"schema":SCHEMA,"generation":g,"fingerprint":f,"routes":{k:"pending" for k in ROUTES},"attempts":0,"retry_at":0,"status":"pending"}
  if all(d["routes"].get(k)=="passed" for k in ROUTES):return "passed"
  if d["attempts"]>=MAX_ATTEMPTS or d["retry_at"]>clock():return "cooldown_or_exhausted"
  call=adapters_fn(root);failed=False;deadline=time.monotonic()+25
  for k in ROUTES:
   if d["routes"].get(k)=="passed":continue
   if time.monotonic()>=deadline-2 or not idle(health_fn()) or generation_fn()!=g or fingerprint_fn(root)!=f:break
   try:
    prior=signal.signal(signal.SIGALRM,lambda *_:(_ for _ in ()).throw(TimeoutError("canary timeout")))
    try:
     signal.alarm(max(1,min(per_route_timeout,int(deadline-time.monotonic()))));ok=call[k]() is True
    finally:signal.alarm(0);signal.signal(signal.SIGALRM,prior)
   except Exception:ok=False
   if generation_fn()!=g or fingerprint_fn(root)!=f:return "deferred"
   d["routes"][k]="passed" if ok else "failed";failed|=not ok
   if failed:
    d["attempts"]+=1;d["retry_at"]=clock()+COOLDOWN
    d["status"]="failed";d["checked_at"]=clock();save(root,d);return "failed"
   d["status"]="pending";d["checked_at"]=clock();save(root,d)
  d["status"]="passed" if all(d["routes"].get(k)=="passed" for k in ROUTES) else "pending"
  d["checked_at"]=clock();save(root,d);return d["status"]
def maybe_probe(root):
 """Nonblocking process admission; all health/proof checks are performed in child."""
 global _last_launch,_proc
 with _LOCK:
  now=time.monotonic()
  if now-_last_launch<15 or (_proc is not None and _proc.poll() is None):return False
  _last_launch=now
  try:
   _proc=subprocess.Popen([sys.executable,str(Path(__file__).resolve()),"--probe",str(Path(root).resolve())],cwd=str(Path(__file__).resolve().parent),stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
   return True
  except (OSError,ValueError,TypeError):return False
if __name__=="__main__":
 os.umask(0o077)
 if len(sys.argv)!=3 or sys.argv[1]!="--probe":raise SystemExit(2)
 try:run(Path(sys.argv[2]))
 except Exception:raise SystemExit(1) from None
