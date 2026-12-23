import os,tempfile,threading,time,unittest,socket,stat
from pathlib import Path
from unittest.mock import patch
import qwen_worker as q
def req(mode,text="synthetic"):
 return {"mode":mode,"messages":[{"role":"system","content":"test"},{"role":"user","content":text}]}
class Fake:
 ready=True;network_denied=True
 def __init__(self):self.calls=[];self.enter=threading.Event();self.release=threading.Event()
 def start(self):self.ready=True;self.network_denied=True
 def ask(self,data,timeout):
  self.calls.append(data["mode"]);self.enter.set()
  if data["messages"][-1]["content"]=="first":self.release.wait(5)
  return "OK"
 def stop(self):self.ready=False
class T(unittest.TestCase):
 def test_priority_and_source_counters(self):
  b=Fake();d=q.Dispatcher(b);out=[]
  def go(m,v):out.append(d.submit(req(m,v),7))
  def wait(n):
   for _ in range(100):
    if d.health()["queued"]==n:return
    time.sleep(.01)
   self.fail("queue did not reach expected count")
  t=threading.Thread(target=go,args=("offline","first"));t.start();self.assertTrue(b.enter.wait(2))
  g=threading.Thread(target=go,args=("gateway","second"));g.start();wait(1)
  w=threading.Thread(target=go,args=("watch","third"));w.start();wait(2)
  state=d.health();self.assertEqual(state["sources"]["watch"]["queued"],1);self.assertEqual(state["sources"]["offline"]["inflight"],1)
  b.release.set()
  for x in (t,g,w):x.join(8)
  self.assertEqual(b.calls,["offline","watch","gateway"]);self.assertEqual(len(out),3);self.assertTrue(all(x["status"]=="response_ready" for x in out))
  self.assertEqual(d.health()["done"],3);self.assertEqual(d.health()["sources"]["watch"]["done"],1);d.close()
 def test_real_unix_socket_owner_only(self):
  with tempfile.TemporaryDirectory() as tmp:
   sock=Path(tmp)/"s.sock";d=q.Dispatcher(Fake())
   with q.Server(sock,d) as server:
    sock.chmod(0o600);t=threading.Thread(target=server.serve_forever,daemon=True);t.start()
    try:
     self.assertTrue(q.health(sock)["network_denied"])
     self.assertEqual(q.infer("telegram",req("telegram")["messages"],sock=sock),"OK")
     self.assertEqual(q.health(sock)["sources"]["telegram"]["done"],1)
     sock.chmod(0o666)
     self.assertFalse(q.health(sock)["worker_ready"])
     with self.assertRaises(PermissionError):q.infer("gateway",req("gateway")["messages"],sock=sock)
    finally:server.shutdown();t.join(3);d.close()
 def test_offline_and_invalid_input(self):
  with tempfile.TemporaryDirectory() as tmp:
   p=Path(tmp)/"missing.sock";self.assertFalse(q.health(p)["worker_ready"]);self.assertEqual(q.health(p)["status"],"offline")
   with self.assertRaises(OSError):q.infer("gateway",req("gateway")["messages"],sock=p)
  for data in (req("other"),req("gateway","x"*25000),{"mode":"watch","messages":[{"role":"user","content":"x"}]}):
   with self.assertRaises(ValueError):q.validate(data)
 def test_bounded_queue_no_automatic_retry(self):
  b=Fake();d=q.Dispatcher(b,capacity=1);results=[]
  t=threading.Thread(target=lambda:results.append(d.submit(req("offline","first"),3)));t.start();self.assertTrue(b.enter.wait(1))
  t2=threading.Thread(target=lambda:results.append(d.submit(req("gateway"),3)));t2.start()
  for i in range(100):
   if d.health()["queued"]:break
   time.sleep(.01)
  self.assertEqual(d.submit(req("watch"),3)["status"],"blocked")
  b.release.set();t.join(4);t2.join(4);d.close();self.assertEqual(b.calls,["offline","gateway"])
 def test_network_probe_fail_closed(self):
  class Sock:
   def __enter__(self):return self
   def __exit__(self,*a):pass
   def settimeout(self,*a):pass
   def connect(self,*a):raise OSError(1,"denied")
  with patch("qwen_worker.socket.socket",return_value=Sock()):self.assertTrue(q.isolated())
  class Open(Sock):
   def connect(self,*a):raise ConnectionRefusedError(61,"refused")
  with patch("qwen_worker.socket.socket",return_value=Open()):self.assertFalse(q.isolated())
if __name__=="__main__":unittest.main()
