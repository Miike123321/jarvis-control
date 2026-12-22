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
if __name__=="__main__": unittest.main()
