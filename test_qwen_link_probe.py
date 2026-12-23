import tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import qwen_link_probe as q
class T(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.now=100;self.g="g1";self.f="f1";self.busy=False;self.denied=True;self.calls=[];self.bad=set()
  self.kw=dict(health_fn=lambda:{"worker_ready":True,"network_denied":self.denied,"busy":self.busy,"queued":0},generation_fn=lambda:self.g,fingerprint_fn=lambda r:self.f)
 def tearDown(self):self.tmp.cleanup()
 def call(self,k):
  self.calls.append(k);return k not in self.bad
 def probe(self):return q.run(self.root,**self.kw,adapters_fn=lambda r:{k:lambda k=k:self.call(k) for k in q.ROUTES},clock=lambda:self.now)
 def status(self):return q.status(self.root,**self.kw)
 def test_pass_once_and_generation_change(self):
  self.assertEqual(self.probe(),"passed");self.assertEqual(self.calls,list(q.ROUTES));self.assertEqual(self.status()["status"],"passed");self.assertTrue(self.status()["current"])
  self.assertEqual(self.probe(),"passed");self.assertEqual(len(self.calls),4)
  self.g="g2";self.assertFalse(self.status()["current"]);self.assertEqual(self.status()["status"],"pending");self.assertEqual(self.probe(),"passed");self.assertEqual(len(self.calls),8)
  self.f="f2";self.assertFalse(self.status()["current"]);self.assertEqual(self.status()["routes"]["watch"],"pending")
 def test_busy_does_not_call_or_create_proof(self):
  self.busy=True;self.assertEqual(self.probe(),"deferred");self.assertFalse(self.calls);self.assertEqual(q.read(self.root),{})
  self.busy=False;self.denied=False;self.assertEqual(self.probe(),"deferred");self.assertFalse(self.calls);self.assertEqual(self.status()["status"],"offline")
 def test_failure_cooldown_max2_without_repeating_pass(self):
  self.bad={"offline"};self.assertEqual(self.probe(),"failed");self.assertEqual(self.calls,["gateway","offline"]);self.assertEqual(self.status()["routes"]["offline"],"failed")
  self.assertEqual(self.probe(),"cooldown_or_exhausted");self.now+=31;self.assertEqual(self.probe(),"failed");self.assertEqual(self.calls,["gateway","offline","offline"]);self.now+=31;self.assertEqual(self.probe(),"cooldown_or_exhausted");self.assertEqual(self.status()["attempts"],2)
 def test_partial_then_pass(self):
  self.bad={"watch"};self.assertEqual(self.probe(),"failed");self.bad.clear();self.now+=31;self.assertEqual(self.probe(),"passed");self.assertEqual(self.calls,list(q.ROUTES)+["watch"]);self.assertEqual(self.status()["status"],"passed")
  p=self.root/"qwen-link-probe/proof.json";self.assertEqual(p.stat().st_mode&0o777,0o600);self.assertNotIn("8+9",p.read_text())
 def test_nonblocking_launch_throttle(self):
  class P:
   def poll(self):return None
  with patch.object(q,"_last_launch",0),patch.object(q,"_proc",None),patch.object(q.subprocess,"Popen",return_value=P()) as fn:
   self.assertTrue(q.maybe_probe(self.root));self.assertFalse(q.maybe_probe(self.root));self.assertEqual(fn.call_count,1)
if __name__=="__main__":unittest.main()
