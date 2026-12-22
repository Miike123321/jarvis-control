import tempfile,unittest
from pathlib import Path
from workspace_decisions import DecisionStore
class DecisionTests(unittest.TestCase):
 def setUp(self):
  self.t=tempfile.TemporaryDirectory();self.s=DecisionStore(Path(self.t.name)/"d.sqlite")
 def tearDown(self):self.t.cleanup()
 def create(self):return self.s.create("1","Approve scope?","https://example.test/source","Blocking change",["A","B"])
 def test_idempotent_and_scope(self):
  a=self.create();self.assertEqual(a["id"],self.create()["id"]);self.assertEqual(len(self.s.list("1")),1);self.assertEqual(self.s.list("2"),[])
  with self.assertRaises(ValueError):self.s.create("1","Approve scope?","https://example.test/source","Changed",["A","B"])
 def test_explicit_choice_and_revision(self):
  a=self.create()
  with self.assertRaises(ValueError):self.s.resolve(a["id"],1,"approved","C")
  b=self.s.resolve(a["id"],1,"approved","A");self.assertEqual(b["revision"],2);self.assertEqual(b["choice"],"A")
  with self.assertRaises(ValueError):self.s.resolve(a["id"],1,"rejected")
 def test_deferral_and_reopen(self):
  a=self.create()
  with self.assertRaises(ValueError):self.s.resolve(a["id"],1,"deferred")
  b=self.s.resolve(a["id"],1,"deferred",followup="2026-12-23");self.assertEqual(b["status"],"deferred")
  self.assertEqual(self.s.resolve(a["id"],2,"rejected")["status"],"rejected")
 def test_source_required(self):
  with self.assertRaises(ValueError):self.s.create("1","X","javascript:bad","Y",["A","B"])
if __name__=="__main__":unittest.main()
