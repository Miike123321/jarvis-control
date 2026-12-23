import tempfile,unittest,sqlite3,json,time
from pathlib import Path
from contextlib import closing
from durable_tasks import DurableTasks
from harness_recovery import recover,startup,snapshot
from project_chat import ProjectChat
from project_intake_runner import IntakeService
from artifact_export import ArtifactService
from storyboard import Storyboards
from unittest.mock import patch
BRIEF="Название: NOVA\nПроблема: долгий поиск\nЦель: быстрый поиск\nВладелец: PO\nВходит: поиск\nНе входит: рассылки"
class Tests(unittest.TestCase):
 def setUp(self):self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
 def tearDown(self):self.tmp.cleanup()
 def chat(self):return ProjectChat(self.root/"pm-decisions.sqlite",self.root/"project-chat-queue.sqlite")
 def test_chat_interrupted_before_enqueue(self):
  s=self.chat()
  with closing(s.db()) as c:c.execute("INSERT INTO project_chat(id,project_id,body,context,status,created,updated) VALUES('r1','15','secret test','{}','queued',?,?)",(time.time(),time.time()))
  self.assertEqual(recover(self.root)["chat"],1);self.assertEqual(recover(self.root)["chat"],0)
  state=snapshot(self.root);self.assertEqual(state["counts"]["queued"],1);self.assertEqual(state["items"][0]["project"],"15");self.assertNotIn("secret test",json.dumps(state))
 def test_chat_uncertain_never_retries_and_done_reconciles(self):
  s=self.chat();t=s.submit("15","req","hello",{})
  q=DurableTasks(str(s.queue_path));claim=q.claim("test",lease_seconds=1);q.db.execute("UPDATE tasks SET lease_until=? WHERE id=?",(time.time()-1,t["task_id"]))
  with closing(s.db()) as c:c.execute("UPDATE project_chat SET status='running' WHERE id='req'")
  self.assertEqual(recover(self.root)["chat"],0);self.assertEqual(snapshot(self.root)["counts"]["blocked"],1)
  self.assertEqual(q.get(t["task_id"])["attempts"],1)
  with closing(s.db()) as c:c.execute("UPDATE project_chat SET status='done',answer='committed' WHERE id='req'")
  self.assertEqual(recover(self.root)["chat"],1);self.assertEqual(q.get(t["task_id"])["state"],"succeeded");q.close()
 def test_intake_crash_before_enqueue(self):
  s=IntakeService(self.root/"intake.sqlite",self.root/"unused")
  r=s.create("r1",BRIEF);rev=r["plan"]["revision"]
  with patch.object(s,"ensure_tasks",side_effect=RuntimeError("crash")):
   with self.assertRaises(RuntimeError):s.start("r1",rev)
  n=recover(self.root)["intake"];self.assertGreater(n,0);self.assertEqual(recover(self.root)["intake"],0);self.assertEqual(snapshot(self.root)["counts"]["queued"],n)
 def test_intake_unapproved_never_enqueues(self):
  s=IntakeService(self.root/"intake.sqlite",self.root/"unused");s.create("r1",BRIEF)
  with closing(s.db()) as c:c.execute("UPDATE intake_runs SET phase='running',author='codex',approved='wrong' WHERE id='r1'")
  self.assertEqual(recover(self.root)["intake"],0);self.assertEqual(snapshot(self.root)["counts"],{})
 def test_no_remote_command_retry_or_payload(self):
  p=self.root/"state.sqlite";p.touch(mode=0o600)
  with closing(sqlite3.connect(p)) as c:
   c.execute("CREATE TABLE remote_tasks(id TEXT,status TEXT,created_at TEXT,started_at TEXT,finished_at TEXT,command TEXT)")
   c.execute("INSERT INTO remote_tasks VALUES('r','running','2000-01-01T00:00:00+00:00',NULL,NULL,'secret command')");c.commit()
  self.assertEqual(startup(self.root,launch=False),{"chat":0,"intake":0,"export":0})
  state=snapshot(self.root);self.assertEqual(state["counts"]["needs_check"],1);self.assertNotIn("secret command",str(state))
 def test_export_queued_recovery(self):
  s=ArtifactService(self.root)
  with closing(s.db()) as c:c.execute("INSERT INTO artifact_exports(id,scope,source_id,kind,revision,spec,state,created) VALUES('exp-test','project:15','s1','pptx','1','{}','queued',?)",(time.time(),))
  with patch.object(ArtifactService,"check_current",return_value=None):self.assertEqual(recover(self.root)["export"],1);self.assertEqual(recover(self.root)["export"],0)
  self.assertEqual(snapshot(self.root)["counts"]["queued"],1)
if __name__=="__main__":unittest.main()
