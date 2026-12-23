"""Owner-only local Qwen dispatcher with a single network-denied MLX process."""
from pathlib import Path
import os,sys,json,socket,socketserver,stat,fcntl,threading,queue,time,signal,subprocess,select,errno,contextlib,itertools
SOCKET=Path.home()/".jarvis-qwen/worker.sock"
SANDBOX=Path("/usr/bin/sandbox-exec")
PROFILE="(version 1)(allow default)(deny network*)"
MAX_WIRE=65536
MODES={"watch":(12,0.0,0),"telegram":(400,.3,1),"gateway":(400,.2,1),"offline":(640,.2,1)}
def pack(v):return json.dumps(v,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode("utf-8")+b"\n"
def owned(path,kind,mode=0o077):
 st=Path(path).lstat()
 if not kind(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&mode:raise PermissionError("private owner-only endpoint required")
 return st
def validate(data):
 if not isinstance(data,dict) or set(data)!={"mode","messages"} or data["mode"] not in MODES:raise ValueError("invalid local request")
 msgs=data["messages"]
 if not isinstance(msgs,list) or not 2<=len(msgs)<=12 or any(not isinstance(m,dict) or set(m)!={"role","content"} or m["role"] not in ("system","user","assistant") or not isinstance(m["content"],str) or not m["content"].strip() for m in msgs) or msgs[0]["role"]!="system" or msgs[-1]["role"]!="user" or any(m["role"]=="system" for m in msgs[1:]):raise ValueError("invalid bounded local messages")
 if sum(len(m["content"]) for m in msgs)>24000 or len(pack(data))>MAX_WIRE:raise ValueError("request too large")
 return data
def exchange(data,sock=SOCKET,timeout=110):
 sock=Path(sock);owned(sock.parent,stat.S_ISDIR);owned(sock,stat.S_ISSOCK)
 with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as s:
  s.settimeout(timeout);s.connect(str(sock));s.sendall(pack(data))
  with s.makefile("rb") as r:
   line=r.readline(MAX_WIRE+1)
   if len(line)>MAX_WIRE or not line.endswith(b"\n"):raise RuntimeError("local worker response incomplete")
   out=json.loads(line)
   if not isinstance(out,dict):raise RuntimeError("invalid local worker response")
   return out
def empty_sources():return {m:{"queued":0,"done":0,"blocked":0,"inflight":0} for m in MODES}
def health(sock=SOCKET):
 try:return exchange({"health":True},sock,2)
 except (OSError,ValueError,RuntimeError):return {"ready":False,"worker_ready":False,"network_denied":False,"status":"offline","queued":0,"busy":False,"done":0,"blocked":0,"sources":empty_sources()}
def infer(mode,messages,*,sock=SOCKET,timeout=110):
 data=validate({"mode":mode,"messages":messages})
 out=exchange(data,sock,timeout)
 if out.get("status")!="response_ready" or not isinstance(out.get("answer"),str) or not out["answer"].strip() or len(out["answer"])>6000:raise RuntimeError("local Qwen unavailable; no cloud fallback")
 return out["answer"].strip()
def isolated():
 try:
  with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as s:
   s.settimeout(1);s.connect(("127.0.0.1",9))
 except OSError as e:return e.errno in (errno.EPERM,errno.EACCES)
 return False
def env_for(llm):
 env={k:v for k,v in os.environ.items() if k in ("PATH","HOME","USER","LOGNAME","TMPDIR","LANG","LC_ALL","LC_CTYPE")}
 env.update(HF_HOME=str(llm/"hf-cache"),HF_HUB_OFFLINE="1",TRANSFORMERS_OFFLINE="1",HF_HUB_DISABLE_TELEMETRY="1",PYTHONNOUSERSITE="1")
 return env
class Backend:
 def __init__(self,root,lock_fd=None):
  self.llm=Path(root)/"local-llm";self.proc=None;self._ready=False;self._network_denied=False;self.buffer=b"";self.lock_fd=lock_fd
 @property
 def ready(self):return self._ready and self.proc is not None and self.proc.poll() is None
 @property
 def network_denied(self):return self._network_denied and self.ready
 def read(self,timeout):
  deadline=time.monotonic()+timeout
  while b"\n" not in self.buffer:
   left=deadline-time.monotonic()
   if left<=0 or not select.select([self.proc.stdout],[],[],left)[0]:raise TimeoutError("local inference timeout")
   chunk=os.read(self.proc.stdout.fileno(),4096)
   if not chunk:raise RuntimeError("local inference stopped")
   self.buffer+=chunk
   if len(self.buffer)>MAX_WIRE:raise RuntimeError("worker response too large")
  line,self.buffer=self.buffer.split(b"\n",1);return json.loads(line)
 def start(self):
  self.stop();py=self.llm/".venv/bin/python";model=self.llm/"model"
  if not SANDBOX.is_file() or not py.is_file() or not (model/"config.json").is_file() or not any(model.glob("*.safetensors")):raise RuntimeError("model files or sandbox unavailable")
  self.proc=subprocess.Popen([str(SANDBOX),"-p",PROFILE,str(py),"-u",str(Path(__file__).resolve()),"--infer",str(model)],cwd=str(self.llm),env=env_for(self.llm),stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,start_new_session=True,bufsize=0,pass_fds=(self.lock_fd,) if self.lock_fd is not None else ())
  try:
   state=self.read(45)
   if state!={"ready":True,"network_denied":True}:raise RuntimeError("local model isolation unverified")
   self._ready=True;self._network_denied=True
  except Exception:self.stop();raise
 def ask(self,data,timeout):
  if not self.ready or not self.proc or self.proc.poll() is not None:self.start()
  try:
   payload=pack(data);self.proc.stdin.write(payload);self.proc.stdin.flush();r=self.read(timeout)
   if not isinstance(r,dict) or r.get("status")!="response_ready" or not isinstance(r.get("answer"),str) or not r["answer"].strip():raise RuntimeError("local inference failed")
   return r["answer"]
  except Exception:self.stop();raise
 def stop(self):
  self._ready=False;self._network_denied=False;self.buffer=b""
  proc,self.proc=self.proc,None
  if proc and proc.poll() is None:
   try:os.killpg(proc.pid,signal.SIGTERM)
   except ProcessLookupError:pass
   try:proc.wait(3)
   except subprocess.TimeoutExpired:
    try:os.killpg(proc.pid,signal.SIGKILL)
    except ProcessLookupError:pass
    proc.wait(3)
  if proc:
   if proc.stdin:proc.stdin.close()
   if proc.stdout:proc.stdout.close()
class Dispatcher:
 def __init__(self,backend,capacity=8):
  self.backend=backend;self.jobs=queue.PriorityQueue(capacity);self.seq=itertools.count();self.stopping=threading.Event();self.busy=False;self.success=0;self.failed=0;self.sources=empty_sources();self.metrics_lock=threading.Lock()
  self.thread=threading.Thread(target=self.work,daemon=True);self.thread.start()
 def health(self):
  with self.metrics_lock:
   ready=bool(self.backend.ready)
   return {"ready":ready,"worker_ready":ready,"network_denied":bool(self.backend.network_denied),"status":"ready" if ready else "starting","queued":self.jobs.qsize(),"busy":self.busy,"done":self.success,"blocked":self.failed,"sources":{k:dict(v) for k,v in self.sources.items()}}
 def submit(self,data,timeout=105):
  data=validate(data)
  if not self.backend.ready:return {"status":"blocked","reason":"local worker not ready"}
  done=threading.Event();result={}
  item=(MODES[data["mode"]][2],next(self.seq),time.monotonic()+timeout,data,done,result)
  with self.metrics_lock:
   try:self.jobs.put_nowait(item)
   except queue.Full:return {"status":"blocked","reason":"local queue full"}
   self.sources[data["mode"]]["queued"]+=1
  if not done.wait(timeout):return {"status":"blocked","reason":"local queue deadline exceeded"}
  return result
 def work(self):
  # Retry startup in the same daemon only when no inference is in progress.
  # A failed individual request is never retried.
  backoff=0
  while not self.stopping.is_set():
   if not self.backend.ready:
    try:self.backend.start();backoff=0
    except Exception:
     backoff=min(30,backoff+5);self.stopping.wait(backoff);continue
   try:_,_,deadline,data,done,result=self.jobs.get(timeout=.3)
   except queue.Empty:continue
   mode=data["mode"]
   with self.metrics_lock:
    self.busy=True;self.sources[mode]["queued"]-=1;self.sources[mode]["inflight"]+=1
   try:
    remaining=deadline-time.monotonic()
    if remaining<2:raise TimeoutError()
    answer=self.backend.ask(data,min(remaining,90 if data["mode"]!="watch" else 25))
    if not isinstance(answer,str) or not answer.strip() or len(answer)>6000:raise RuntimeError()
    result.update(status="response_ready",answer=answer.strip())
    with self.metrics_lock:self.success+=1;self.sources[mode]["done"]+=1
   except Exception:
    result.update(status="blocked",reason="local inference blocked")
    with self.metrics_lock:self.failed+=1;self.sources[mode]["blocked"]+=1
   finally:
    with self.metrics_lock:self.busy=False;self.sources[mode]["inflight"]-=1
    done.set();self.jobs.task_done()
 def close(self):self.stopping.set();self.thread.join(2);self.backend.stop()
class Handler(socketserver.StreamRequestHandler):
 def handle(self):
  self.request.settimeout(5)
  try:
   raw=self.rfile.readline(MAX_WIRE+1)
   if len(raw)>MAX_WIRE or not raw.endswith(b"\n"):raise ValueError()
   data=json.loads(raw)
   out=self.server.dispatcher.health() if data=={"health":True} else self.server.dispatcher.submit(data)
   self.wfile.write(pack(out))
  except (OSError,ValueError,TypeError,KeyError):pass
class Server(socketserver.ThreadingMixIn,socketserver.UnixStreamServer):
 daemon_threads=True
 def __init__(self,sock,dispatcher):
  self.dispatcher=dispatcher;self.slots=threading.BoundedSemaphore(14)
  super().__init__(str(sock),Handler)
 def process_request(self,request,address):
  if not self.slots.acquire(False):
   try:request.sendall(pack({"status":"blocked","reason":"local worker busy"}))
   except OSError:pass
   self.shutdown_request(request);return
  try:super().process_request(request,address)
  except BaseException:self.slots.release();raise
 def process_request_thread(self,*args):
  try:super().process_request_thread(*args)
  finally:self.slots.release()
def serve(root,sock=SOCKET,backend=None):
 sock=Path(sock);sock.parent.mkdir(mode=0o700,parents=True,exist_ok=True);owned(sock.parent,stat.S_ISDIR)
 fd=os.open(sock.parent/"worker.lock",os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
 with os.fdopen(fd,"wb") as lock:
  owned(sock.parent/"worker.lock",stat.S_ISREG);fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
  if os.path.lexists(sock):owned(sock,stat.S_ISSOCK);sock.unlink()
  dispatcher=Dispatcher(backend or Backend(root,lock.fileno()))
  try:
   with Server(sock,dispatcher) as s:
    sock.chmod(0o600);s.serve_forever(poll_interval=.3)
  finally:
   dispatcher.close()
   if os.path.lexists(sock):owned(sock,stat.S_ISSOCK);sock.unlink()
def child(model_path):
 if not isolated():raise RuntimeError("network denial missing")
 # No worker memory, tools, data retrieval, or private context access.
 output=sys.stdout
 with contextlib.redirect_stdout(sys.stderr):
  from mlx_lm import load,generate
  from mlx_lm.sample_utils import make_sampler
  model,tok=load(str(Path(model_path).resolve(strict=True)),tokenizer_config={"trust_remote_code":False})
 output.write('{"ready":true,"network_denied":true}\n');output.flush()
 for line in sys.stdin.buffer:
  try:
   if len(line)>MAX_WIRE:raise ValueError()
   d=validate(json.loads(line));tokens,temp,_=MODES[d["mode"]]
   with contextlib.redirect_stdout(sys.stderr):
    prompt=tok.apply_chat_template(d["messages"],add_generation_prompt=True,tokenize=False)
    answer=generate(model,tok,prompt=prompt,max_tokens=tokens,sampler=make_sampler(temp=temp),verbose=False).strip()
   if not answer:raise RuntimeError()
   out={"status":"response_ready","answer":answer[:6000]}
  except Exception:out={"status":"blocked","reason":"local inference failed"}
  output.write(pack(out).decode());output.flush()
if __name__=="__main__":
 os.umask(0o077)
 try:
  if len(sys.argv)==3 and sys.argv[1]=="--infer":child(sys.argv[2])
  elif len(sys.argv) in (3,4) and sys.argv[1]=="--serve":
   signal.signal(signal.SIGTERM,lambda *_:sys.exit(0))
   serve(Path(sys.argv[2]),Path(sys.argv[3]) if len(sys.argv)==4 else SOCKET)
  else:raise ValueError()
 except Exception:raise SystemExit(1) from None
