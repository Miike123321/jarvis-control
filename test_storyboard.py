import tempfile,unittest
from pathlib import Path
from storyboard import Storyboards
class StoryboardTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.s=Storyboards(Path(self.tmp.name)/"test.sqlite")
  self.d=self.s.create("demo","Synthetic presentation",[{"title":"Problem","content":"Old"},{"title":"Solution","content":"Keep"}],audience="demo")
 def tearDown(self):self.tmp.cleanup()
 def test_edit_preserves_other_slide(self):
  a,b=self.d["slides"];r=self.s.edit_slide(self.d["id"],a["id"],1,{"content":"New","visual":"Diagram"})
  self.assertEqual(r["slides"][1],b);self.assertEqual(r["slides"][0]["id"],a["id"]);self.assertEqual(r["revision"],2)
  self.assertEqual([x["revision"] for x in self.s.history(self.d["id"])],[1,2])
 def test_revision_conflict_approval_and_selection(self):
  a,b=self.d["slides"]
  with self.assertRaises(ValueError):self.s.generation_plan(self.d["id"],1,[a["id"]])
  self.s.approve(self.d["id"],1);plan=self.s.generation_plan(self.d["id"],1,[a["id"]])
  self.assertEqual(plan["slides"],[a]);self.assertEqual(plan["status"],"approved_plan_not_generated")
  self.s.edit_slide(self.d["id"],a["id"],1,{"title":"Changed"})
  with self.assertRaises(ValueError):self.s.edit_slide(self.d["id"],b["id"],1,{"title":"Conflict"})
  with self.assertRaises(ValueError):self.s.generation_plan(self.d["id"],2,[a["id"]])
 def test_invalid_ref(self):
  with self.assertRaises(ValueError):self.s.edit_slide(self.d["id"],self.d["slides"][0]["id"],1,{"sources":["javascript:bad"]})
 def test_append_and_list_preserves_earlier(self):
  self.s.approve(self.d["id"],1)
  d=self.s.append_slide(self.d["id"],1,{"title":"New slide","visual":"Draw chart"})
  self.assertEqual(d["slides"][:2],self.d["slides"]);self.assertIsNone(d["approved_revision"]);self.assertEqual(self.s.list("demo")[0]["slide_count"],3)
  self.assertEqual(self.s.list("other"),[])
if __name__=="__main__":unittest.main()
