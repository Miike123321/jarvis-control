import tempfile,unittest,time,sqlite3,json
from pathlib import Path
from offline_project import Offline,local_context
from contextlib import closing
def ctx(root,p,q):
 if p not in ("1","2"):raise ValueError("project")
 return {"project_id":p,"registry_read_at":"2026-12-22","evidence":[]}
class TestOffline(unittest.TestCase):
 def setUp(self):
  self.d=tempfile.TemporaryDirectory();self.calls=[];self.root=Path(self.d.name)
  def runner(root,context,history,body):self.calls.append((context,body));return "Проверенный синтетический черновик"
  self.s=Offline(self.root,runner=runner,context=ctx)
 def tearDown(self):self.d.cleanup()
 def test_offline_chat_isolated_idempotent(self):
  self.s.submit("1","req-1","question");self.s.submit("1","req-1","question");self.s.drain();self.s.drain()
  self.assertEqual(len(self.calls),1);self.assertEqual(self.s.view("1")["messages"][0]["status"],"done");self.assertEqual(self.s.view("2")["messages"],[])
  with self.assertRaises(ValueError):self.s.submit("2","req-1","question")
 def test_draft_local_review_and_revision(self):
  self.s.submit("1","req-1","task");self.s.drain();r=self.s.save("1","req-1","task","Title","Content")
  self.assertEqual(r["state"],"draft")
  with self.assertRaises(ValueError):self.s.save("2","req-1","task","Title","Content")
  rr=self.s.revise("1",r["id"],1,"Title","Revised","review");self.assertEqual(rr["state"],"needs_review");self.assertEqual(rr["revision"],2)
  with self.assertRaises(ValueError):self.s.revise("1",r["id"],1,"Title","old","review")
  self.assertEqual(self.s.view("2")["drafts"],[])
 def test_stale_lease_does_not_retry(self):
  self.s.submit("1","req-1","task")
  with closing(self.s.db()) as c:c.execute("UPDATE messages SET status='running',lease=? WHERE id='req-1'",(time.time()-1,))
  self.s.drain();self.assertEqual(self.calls,[]);self.assertEqual(self.s.view("1")["messages"][0]["status"],"blocked")
 def test_context_snapshot_scope(self):
  p=self.root/"project-portfolio.json";p.write_text(json.dumps({"readAt":"2026","projects":[{"id":"1","name":"NOVA"},{"id":"2","name":"secret other"}]}));p.chmod(0o600)
  c=local_context(self.root,"1","term",bundle=lambda q:{"brief":"NOVA","verified_at":"2026","sections":{"overview":[{"title":"Term","body":"facts"}]}},discussions=lambda:{"projects":{}})
  self.assertNotIn("secret other",str(c));self.assertEqual(c["evidence"][0]["title"],"Term")
if __name__=="__main__":unittest.main()
