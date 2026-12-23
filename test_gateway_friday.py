import subprocess,tempfile,unittest,json,os
from pathlib import Path
from unittest.mock import patch
import gateway_friday as g
class FridayTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.llm=self.root/"local-llm"
  (self.llm/"model").mkdir(parents=True);(self.llm/".venv/bin").mkdir(parents=True);(self.llm/".venv/bin/python").touch();(self.llm/"model/config.json").touch();(self.llm/"model/a.safetensors").touch()
  fake=self.root/"sandbox-exec";fake.touch();self.sandbox_patch=patch.object(g,"SANDBOX",fake);self.sandbox_patch.start();self.addCleanup(self.sandbox_patch.stop)
  self.messages=[{"role":"user","content":"8+9"}]
 def tearDown(self):self.tmp.cleanup()
 def test_isolation_probe_and_env(self):
  def run(args,**kw):
   self.assertEqual(args[:3],[str(g.SANDBOX),"-p",g.PROFILE]);self.assertIn("deny network*",g.PROFILE);self.assertEqual(args[-1],g.PROBE);self.assertEqual(kw["env"]["HF_HUB_OFFLINE"],"1");self.assertNotIn("OPENAI_API_KEY",kw["env"]);return subprocess.CompletedProcess(args,0)
  with patch.dict(os.environ,{"OPENAI_API_KEY":"must-not-pass","GOOGLE_APPLICATION_CREDENTIALS":"must-not-pass"}):
   self.assertTrue(g.isolation_ready(self.root,runner=run))
   self.assertFalse(g.isolation_ready(self.root,runner=lambda *a,**kw:subprocess.CompletedProcess(a,1)))
 def test_only_request_payload_and_sandbox(self):
  from unittest.mock import Mock
  proc=Mock();proc.returncode=0
  def comm(raw,timeout):
   self.assertEqual(json.loads(raw),{"messages":self.messages});self.assertEqual(timeout,100);return ('{"answer":"17"}',None)
  proc.communicate.side_effect=comm
  def popen(args,**kw):
   self.assertEqual(args[:3],[str(g.SANDBOX),"-p",g.PROFILE]);self.assertNotIn("8+9"," ".join(args));self.assertEqual(kw["env"]["HF_HUB_OFFLINE"],"1");self.assertNotIn("GOOGLE_APPLICATION_CREDENTIALS",kw["env"]);return proc
  out=g.run_local(self.root,self.messages,popen=popen);self.assertEqual(out,{"status":"response_ready","response":"17"})
 def test_missing_or_invalid_input_no_start(self):
  self.assertEqual(g.run_local(self.root,[{"role":"user","content":"a"*6001}],popen=lambda *a,**kw:self.fail("must not start"))["status"],"blocked")
  (self.llm/"model/a.safetensors").unlink()
  self.assertFalse(g.isolation_ready(self.root,runner=lambda *a,**kw:self.fail("must not start")))
  self.assertEqual(g.run_local(self.root,self.messages,popen=lambda *a,**kw:self.fail("must not start"))["status"],"blocked")
if __name__=="__main__":unittest.main()
