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
 def test_friday_online_handoff_is_revision_scoped_and_carries_context(self):
  from project_chat import ProjectChat
  from quality_review import Gate
  import subprocess
  calls=[]
  def runner(job,root,cli,subscription_verified):
   calls.append((job.provider,job.prompt))
   return {"status":"response_ready","response":"Проверенный результат" if job.provider=="codex" else '{"needs_owner":false,"issues":[]}'}
  chat=ProjectChat(self.root/"pm-decisions.sqlite",self.root/"queue.sqlite",runner=runner,verify=lambda p:p,auth=lambda args:subprocess.CompletedProcess(args,0,"Logged in using ChatGPT",""))
  chat.record_direct("1","direct-1","Статус",{"name":"synthetic"},"Сохранённый статус")
  seen=[]
  self.s.runner=lambda root,context,history,body:(seen.extend(history) or "Локальный черновик")
  self.s.submit("1","offline-1","Как BA");self.s.drain()
  self.assertTrue(any(x["source"]=="online" and x["answer"]=="Сохранённый статус" for x in seen))
  draft=self.s.save("1","offline-1","document","Synthetic","Черновик только этой редакции")
  with self.assertRaises(ValueError):self.s.review_draft("1",draft["id"],1)
  draft=self.s.revise("1",draft["id"],1,draft["title"],draft["body"],"review")
  h=self.s.review_draft("1",draft["id"],2)
  with self.assertRaises(ValueError):self.s.review_draft("2",draft["id"],2)
  msg="Подготовь проверенный документ по черновику Пятницы."
  chat.submit("1",h["request_id"],msg,{"name":"Demo","friday_handoff":h});chat.drain()
  self.assertEqual([x[0] for x in calls],["codex","gemini"]);self.assertIn(draft["body"],calls[0][1])
  self.assertEqual(self.s.view("1")["drafts"][0]["review_status"],"passed")
  self.assertEqual(chat.view("1")[-1]["quality"]["status"],"passed")
  chat.submit("1",h["request_id"],msg,{"name":"Demo","friday_handoff":h});chat.drain();self.assertEqual(len(calls),2)
  updated=self.s.revise("1",draft["id"],2,draft["title"],"Новая редакция","review")
  self.assertEqual(self.s.view("1")["drafts"][0]["review_status"],"not_sent")
  with self.assertRaises(ValueError):self.s.review_draft("1",draft["id"],2)
 def test_auto_history_excludes_explicit_offline_and_other_projects(self):
  from route_policy import Routes
  from offline_project import auto_history
  for project,rid in (("1","auto"),("1","offline"),("2","other")):
   self.s.submit(project,rid,"msg-"+rid);self.s.drain()
  r=Routes(self.root)
  r.record("auto","1","qwen","короткий вопрос или сводка без внешних действий");r.record("offline","1","qwen","явный выбор Friday Offline");r.record("other","2","qwen","короткий вопрос или сводка без внешних действий")
  h=auto_history(self.root,"1");self.assertEqual([x["body"] for x in h],["msg-auto"])
if __name__=="__main__":unittest.main()
