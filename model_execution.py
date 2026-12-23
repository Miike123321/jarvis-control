"""Shared per-provider lease and prompt-free execution metadata."""
import os,sqlite3,stat,time,uuid,json,fcntl
from pathlib import Path
from contextlib import closing
PROVIDERS={"codex","gemini"}
def safe_file(p):
 fd=os.open(p,os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
 st=os.fstat(fd)
 if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077:
  os.close(fd);raise PermissionError("private model execution file required")
 return fd
def safe_root(root):
 p=Path(root);p.mkdir(mode=0o700,parents=True,exist_ok=True);s=p.lstat()
 if p.is_symlink() or not stat.S_ISDIR(s.st_mode) or s.st_uid!=os.getuid() or s.st_mode&0o077:raise PermissionError("private model execution root required")
 return p
def connect(root):
 p=root/"model-execution.sqlite";fd=safe_file(p);os.close(fd)
 c=sqlite3.connect(p,timeout=5,isolation_level=None)
 c.execute("CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,provider TEXT NOT NULL,state TEXT NOT NULL,started REAL NOT NULL,ended REAL,usage TEXT)")
 return c
class Lease:
 def __init__(self,root,provider):
  if provider not in PROVIDERS:raise ValueError("unsupported provider")
  self.root=safe_root(root);self.provider=provider;self.fd=None;self.id=None
 def __enter__(self):
  self.fd=safe_file(self.root/("model-"+self.provider+".lock"))
  try:
   fcntl.flock(self.fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
   with closing(connect(self.root)) as c:c.execute("UPDATE jobs SET state='uncertain',ended=? WHERE provider=? AND state='running'",(time.time(),self.provider))
   return self
  except BaseException:os.close(self.fd);self.fd=None;raise
 def start(self):
  self.id=uuid.uuid4().hex
  with closing(connect(self.root)) as c:c.execute("INSERT INTO jobs VALUES(?,?, 'running',?,NULL,NULL)",(self.id,self.provider,time.time()))
 def finish(self,result):
  if not self.id:return
  usage={k:v for k,v in result.get("usage",{}).items() if k in ("input_tokens","output_tokens","total_tokens","cached_input_tokens","thinking_tokens","cache_read_tokens") and type(v) is int and v>=0}
  state="done" if result.get("status")=="response_ready" else "blocked"
  with closing(connect(self.root)) as c:c.execute("UPDATE jobs SET state=?,ended=?,usage=? WHERE id=? AND state='running'",(state,time.time(),json.dumps(usage),self.id))
 def __exit__(self,*args):
  if self.fd is not None:os.close(self.fd);self.fd=None
def metrics(root):
 p=Path(root)/"model-execution.sqlite"
 if not p.is_file() or p.is_symlink():return {}
 try:
  st=p.lstat()
  if st.st_uid!=os.getuid() or st.st_mode&0o077:return {}
  out={}
  with closing(sqlite3.connect(p.resolve().as_uri()+"?mode=ro",uri=True,timeout=2)) as c:
   for provider,state,usage in c.execute("SELECT provider,state,usage FROM jobs WHERE started>?",(time.time()-86400,)):
    row=out.setdefault(provider,{"jobs":0,"completed":0,"blocked":0,"uncertain":0,"running":0,"tokens":0,"samples":0})
    row["jobs"]+=1;row[{"done":"completed","blocked":"blocked","uncertain":"uncertain","running":"running"}.get(state,"uncertain")]+=1
    u=json.loads(usage or "{}");t=u.get("total_tokens")
    if type(t) is not int:t=u.get("input_tokens",0)+u.get("output_tokens",0) if type(u.get("input_tokens")) is int and type(u.get("output_tokens")) is int else None
    if type(t) is int:row["tokens"]+=t;row["samples"]+=1
  return out
 except (OSError,ValueError,sqlite3.Error):return {}
