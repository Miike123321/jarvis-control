import unittest
from diagram_draft import create,edit
class DiagramTests(unittest.TestCase):
 def setUp(self):
  self.g=create("bpmn","Synthetic",[{"id":"a","kind":"start","label":"Start"},{"id":"b","kind":"action","label":"Work"}],[{"id":"e","from":"a","to":"b"}])
 def test_edit_node_preserves_other(self):
  r=edit(self.g,1,[{"op":"upsert_node","value":{"id":"b","kind":"action","label":"Changed"}}])
  self.assertEqual(r["draft"]["nodes"][0],self.g["nodes"][0]);self.assertEqual(r["draft"]["edges"],self.g["edges"]);self.assertEqual(self.g["nodes"][1]["label"],"Work");self.assertEqual(r["draft"]["revision"],2)
 def test_dangling_and_delete(self):
  with self.assertRaises(ValueError):edit(self.g,1,[{"op":"remove_node","id":"a"}])
  r=edit(self.g,1,[{"op":"remove_edge","id":"e"},{"op":"remove_node","id":"a"}]);self.assertEqual(len(r["draft"]["nodes"]),1);self.assertEqual(len(r["diff"]),2)
 def test_conflict_and_invalid_position(self):
  with self.assertRaises(ValueError):edit(self.g,2,[{"op":"remove_edge","id":"e"}])
  with self.assertRaises(ValueError):edit(self.g,1,[{"op":"upsert_node","value":{"id":"c","kind":"action","x":float("nan")}}])
if __name__=="__main__":unittest.main()
