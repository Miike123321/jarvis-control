import unittest,subprocess
from setup_status import snapshot
class SetupStatusTests(unittest.TestCase):
 def test_verified_login_without_secret(self):
  def run(args):
   return subprocess.CompletedProcess(args,0,"Logged in using ChatGPT" if args[0]=="codex" else "Signed in as secret@example.test (Google OAuth)","")
  result=snapshot(locate=lambda name:name,runner=run,version=(3,14))
  self.assertEqual(result["steps"]["ai-login"]["status"],"connected")
  self.assertNotIn("secret@example.test",str(result))
  self.assertEqual(result["steps"]["launch"]["status"],"unknown")
 def test_broken_providers(self):
  result=snapshot(locate=lambda name:None,runner=lambda args:None,version=(3,9))
  self.assertEqual(result["steps"]["device-readiness"]["status"],"blocked")
  self.assertEqual(result["steps"]["ai-login"]["status"],"blocked")
 def test_live_status_does_not_assume_drive(self):
  from unittest.mock import patch
  facts={"watch":True,"watch_enabled":True,"allowed":104,"friday_watch":True,"local_model":True,"friday":True,"gateway":True,"drive":"not_connected"}
  def run(args):return subprocess.CompletedProcess(args,0,{"codex":"logged in using chatgpt","agy":"Google OAuth","gh":"Logged in to github.com account private"}.get(args[0],""),"")
  with patch("setup_status.facts",return_value=facts):
   d=snapshot(locate=lambda name:name,runner=run,version=(3,14),root="/tmp")
  self.assertEqual(d["steps"]["gateway-watch"]["status"],"connected")
  self.assertEqual(d["steps"]["launch"]["status"],"connected")
  self.assertEqual(d["steps"]["integrations"]["status"],"disconnected")
  self.assertNotIn("account private",str(d))
 def test_service_commands_are_fixed_and_active_request_blocks_stop(self):
  from unittest.mock import patch
  import tempfile,sqlite3
  from pathlib import Path
  from setup_status import action
  from watch_runtime import WatchStore
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);store=WatchStore(root/"watch.sqlite")
   with patch("setup_status.health_gateway",return_value=True):
    calls=[]
    def run(args,**kw):calls.append(args);return subprocess.CompletedProcess(args,0)
    action(root,"start",runner=run);self.assertTrue(store.enabled());self.assertEqual(calls,[])
    db=root/"gateway.sqlite";db.touch(mode=0o600)
    with sqlite3.connect(db) as c:c.execute("CREATE TABLE gateway_requests(status TEXT)");c.execute("INSERT INTO gateway_requests VALUES('running')")
    with self.assertRaises(ValueError):action(root,"stop",runner=run)
    self.assertTrue(store.enabled());self.assertEqual(calls,[])
    with sqlite3.connect(db) as c:c.execute("DELETE FROM gateway_requests")
    action(root,"stop",runner=run);self.assertFalse(store.enabled());self.assertEqual(calls[0][0:2],["/bin/launchctl","bootout"])
    with self.assertRaises(ValueError):action(root,"other",runner=run)
if __name__=="__main__": unittest.main()
