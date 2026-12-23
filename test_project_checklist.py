import tempfile
import json
import unittest
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from project_checklist import Store, Conflict

class ChecklistTests(unittest.TestCase):
 def setUp(self):
  self.d=tempfile.TemporaryDirectory()
  self.root=Path(self.d.name)
  self.store=Store(self.root)
  self.config=self.root/"project-features.json";self.config.write_text(json.dumps({"projects":{"synthetic":{"checklist":True,"designs":True}}}));self.config.chmod(0o600)
 def tearDown(self):self.d.cleanup()
 def apply(self, rev, action, **extra):
  return self.store.apply(dict(project_id="synthetic",revision=rev,action=action,**extra))
 def test_seed_update_and_reopen_persisted(self):
  data=self.apply(0,"seed",items=[{"text":"Functional test","source":"Explicit local source","group":"Phase A","owner_comment":"PO note"},
                                  {"text":"Another","group":"Phase B","tz_status":"review"}])
  self.assertEqual(data["revision"],1)
  self.assertEqual(len(data["items"]),2)
  ident=data["items"][0]["id"]
  data=self.apply(1,"update",id=ident,fields={"text":"Edited","assignee":"Reviewer","owner_comment":"clarification","acceptance":"verified locally","tz_status":"approved","implementation_status":"done","source":"Proof","group":"New section"})
  self.assertEqual(data["revision"],2)
  row=Store(self.root).view("synthetic")["items"][0]
  self.assertEqual((row["text"],row["assignee"],row["tz_status"],row["implementation_status"],row["group"],row["source"]),("Edited","Reviewer","approved","done","New section","Proof"))
  self.assertEqual(row["owner_comment"],"clarification");self.assertEqual(row["acceptance"],"verified locally")
  self.assertEqual((self.root/"project-checklist.sqlite").stat().st_mode&0o777,0o600)
  with self.assertRaises(ValueError):self.apply(2,"seed",items=[{"text":"Duplicate"}])
 def test_scope_and_stale_rev(self):
  with self.assertRaises(ValueError):self.store.view("other")
  self.assertEqual(list(self.root.iterdir()),[self.config])
  a=self.apply(0,"add",fields={"text":"only enabled project"})
  with self.assertRaises(Conflict):self.apply(0,"update",id=a["items"][0]["id"],fields={"text":"wrong"})
  self.assertEqual(self.store.view("synthetic"),a)
  with self.assertRaises(ValueError):self.store.apply({"project_id":"other","revision":0,"action":"add","fields":{"text":"bad"}})
 def test_reorder_archive_restore_no_deletion(self):
  a=self.apply(0,"seed",items=[{"text":"A"},{"text":"B"}]);one,two=[r["id"] for r in a["items"]]
  a=self.apply(1,"move",id=two,direction=-1)
  self.assertEqual([r["id"] for r in a["items"]],[two,one])
  a=self.apply(2,"archive",id=two)
  self.assertEqual(len(a["items"]),2)
  self.assertEqual([r["id"] for r in a["items"] if r["archived"]],[two])
  with self.assertRaises(ValueError):self.apply(3,"update",id=two,fields={"text":"bad"})
  a=self.apply(3,"restore",id=two)
  self.assertEqual([r["id"] for r in a["items"]],[one,two])
  self.assertTrue(not any(r["archived"] for r in a["items"]))
 def test_invalid_seed_is_atomic_no_model_instructions(self):
  with self.assertRaises(ValueError):self.apply(0,"seed",items=[{"text":"first"},{"text":"bad","tz_status":"external"}])
  self.assertEqual(self.store.view("synthetic")["items"],[])
  with self.assertRaises(ValueError):self.apply(0,"add",fields={"text":"   "})
  with self.assertRaises(ValueError):self.apply(0,"add",fields={"text":"test","private":"bad"})
  with self.assertRaises(ValueError):self.apply(True,"add",fields={"text":"test"})
 def test_concurrent_conflict_no_lost_updates(self):
  a=self.apply(0,"add",fields={"text":"A"});ident=a["items"][0]["id"]
  def worker(text):
   try:self.apply(1,"update",id=ident,fields={"owner_comment":text});return "saved"
   except Conflict:return "stale"
  with ThreadPoolExecutor(max_workers=2) as pool:
   self.assertCountEqual(list(pool.map(worker,["A","B"])),["saved","stale"])
  self.assertEqual(self.store.view("synthetic")["revision"],2)
 def test_insecure_db_rejected(self):
  self.store.view("synthetic")
  p=self.root/"project-checklist.sqlite";p.chmod(0o644)
  with self.assertRaises(PermissionError):self.store.view("synthetic")
  p.unlink();p.symlink_to("/dev/null")
  with self.assertRaises(OSError):self.store.view("synthetic")
if __name__=="__main__":unittest.main()
