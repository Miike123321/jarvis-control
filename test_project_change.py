import unittest,tempfile,json
from pathlib import Path
from project_chat import ProjectChat
from project_change import queue,prepare,payload
from cloud_project_ops import CloudOps,parse
class Tests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
  p=self.root/"project-portfolio.json";p.write_text(json.dumps({"projects":[{"id":"18","name":"NOVA","passport":"https://docs.google.com/document/d/synthetic_test_id/edit"}]}));p.chmod(0o600)
  self.s=ProjectChat(self.root/"pm-decisions.sqlite",self.root/"project-chat-queue.sqlite")
  self.s.record_direct("18","r","test",{},"Reviewed synthetic answer")
  with self.s.db() as c:c.execute("UPDATE project_chat SET quality=? WHERE id='r'",(json.dumps({"status":"passed","author":"codex","reviewer":"gemini"}),))
  self.target=lambda r,p:{"passport":"https://docs.google.com/document/d/synthetic_test_id/edit","boards":[]}
 def tearDown(self):self.tmp.cleanup()
 def test_explicit_passport_append(self):
  r=queue(self.root,"18","r","append_passport",self.target(None,None)["passport"],"Требования",target_fn=self.target)
  queue(self.root,"18","r","append_passport",self.target(None,None)["passport"],"Требования",target_fn=self.target)
  q=CloudOps(self.root/"cloud-project-ops.sqlite");self.assertEqual(q.status(),{"queued":1})
  c=q.claim();self.assertEqual(c["source"],"owner_local_change")
  d=prepare(self.root,c["id"],c["token"],target_fn=self.target);self.assertEqual(d["approved_content"],"Reviewed synthetic answer")
  with self.s.db() as db:db.execute("UPDATE project_chat SET answer='changed' WHERE id='r'")
  with self.assertRaises(ValueError):prepare(self.root,c["id"],c["token"],target_fn=self.target)
 def test_wrong_project_and_unreviewed(self):
  with self.assertRaises(ValueError):queue(self.root,"19","r","append_passport",self.target(None,None)["passport"],"Требования",target_fn=self.target)
  with self.s.db() as c:c.execute("UPDATE project_chat SET quality=NULL WHERE id='r'")
  with self.assertRaises(ValueError):queue(self.root,"18","r","append_passport",self.target(None,None)["passport"],"Требования",target_fn=self.target)
 def test_miro_revision_bound_copy(self):
  graph={"title":"NOVA","nodes":[{"id":"a","kind":"start","label":"Start"}],"edges":[]}
  with self.s.db() as c:
   c.execute("INSERT INTO diagram_drafts(id,project_id,revision,data) VALUES('graph1','18',1,?)",(json.dumps(graph),))
   c.execute("UPDATE project_chat SET artifact=? WHERE id='r'",(json.dumps({"kind":"diagram","id":"graph1","revision":1}),))
  board="https://miro.com/app/board/demo1234=/"
  tf=lambda r,p:{"passport":None,"boards":[{"label":"Synthetic","url":board}]}
  queue(self.root,"18","r","create_miro_diagram",board,target_fn=tf)
  q=CloudOps(self.root/"cloud-project-ops.sqlite");c=q.claim()
  self.assertEqual(prepare(self.root,c["id"],c["token"],target_fn=tf)["approved_content"],graph)
  with self.s.db() as x:x.execute("UPDATE diagram_drafts SET revision=2 WHERE id='graph1'")
  with self.assertRaises(ValueError):prepare(self.root,c["id"],c["token"],target_fn=tf)
 def test_trello_stage_scope(self):
  self.assertEqual(parse("переведи этап 18.01 в Testing"),[{"kind":"move_trello_stage","stage":"18.01","list":"Testing"}])
  q=CloudOps(self.root/"cloud-project-ops.sqlite")
  with self.assertRaises(ValueError):q.submit("17","Wrong","req","переведи этап 18.01 в Testing")
  q.submit("18","NOVA","req","переведи этап 18.01 в Testing");self.assertEqual(q.claim()["ops"][0]["list"],"Testing")
if __name__=="__main__":unittest.main()
