import tempfile,unittest,subprocess
from pathlib import Path
from project_chat import ProjectChat
class ProjectChatTests(unittest.TestCase):
 def setUp(self):
  self.t=tempfile.TemporaryDirectory();p=Path(self.t.name)
  self.calls=[]
  def runner(job,root,cli,subscription_verified):
   self.calls.append(job.prompt);return {"status":"response_ready","response":"Тестовый ответ"}
  self.s=ProjectChat(p/"chat.sqlite",p/"queue.sqlite",runner=runner,locate=lambda name:"codex",auth=lambda args:subprocess.CompletedProcess(args,0,"Logged in using ChatGPT",""))
 def tearDown(self):self.t.cleanup()
 def test_project_context_and_idempotency(self):
  x=self.s.submit("1","request-1","Question",{"name":"Synthetic"})
  self.assertEqual(self.s.submit("1","request-1","Question",{"name":"Synthetic"}),x)
  self.s.drain();self.assertEqual(len(self.calls),1);self.assertIn("Synthetic",self.calls[0])
  self.assertEqual(self.s.view("1")[0]["answer"],"Тестовый ответ");self.assertEqual(self.s.view("2"),[])
  self.s.drain();self.assertEqual(len(self.calls),1)
 def test_failed_provider_does_not_repeat(self):
  self.s.runner=lambda *a,**k:{"status":"blocked"}
  self.s.submit("1","r2","Question",{"name":"Synthetic"});self.s.drain();self.assertEqual(self.s.view("1")[0]["status"],"blocked")
  self.s.drain();self.assertEqual(self.s.view("1")[0]["status"],"blocked")
if __name__=="__main__":unittest.main()
