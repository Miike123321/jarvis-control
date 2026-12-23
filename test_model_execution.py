import tempfile,unittest
from pathlib import Path
from model_execution import Lease,metrics
class TestExecution(unittest.TestCase):
 def test_provider_lease_and_crash_metadata(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp)
   with Lease(root,"codex") as a:
    a.start()
    with self.assertRaises(BlockingIOError):
     with Lease(root,"codex"):pass
    with Lease(root,"gemini") as b:
     b.start();b.finish({"status":"response_ready","usage":{"input_tokens":2,"output_tokens":3,"private":"discard"}})
   with Lease(root,"codex") as c:
    c.start();c.finish({"status":"blocked"})
   m=metrics(root);self.assertEqual(m["codex"]["uncertain"],1);self.assertEqual(m["codex"]["blocked"],1);self.assertEqual(m["gemini"]["tokens"],5)
 def test_reject_insecure_root(self):
  with tempfile.TemporaryDirectory() as tmp:
   p=Path(tmp)/"bad";p.mkdir(mode=0o755);p.chmod(0o755)
   with self.assertRaises(PermissionError):Lease(p,"codex")
if __name__=="__main__":unittest.main()
