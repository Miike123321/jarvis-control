import unittest
from project_workspace import compose,safe_url
class WorkspaceTests(unittest.TestCase):
 def test_project_and_associated_artifacts(self):
  p={"id":"7","name":"Demo","owner":"Example","status":"Active","passport":"https://example.test/passport"}
  r={"project_id":"7","kind":"diagram","source":"demo","external_id":"A","title":"AS-IS","url":"https://example.test/diagram"}
  other={**r,"project_id":"8","external_id":"B"}
  out=compose(p,[r,r,other])
  self.assertEqual(out["section_counts"]["requirements"],1);self.assertEqual(out["section_counts"]["diagrams"],1)
  self.assertEqual(out["section_counts"]["presentations"],0)
 def test_do_not_invent_or_misattribute(self):
  out=compose({"id":"1","name":"Draft"},[{"project_id":"1","kind":"trello","source":"trello","external_id":"X","title":"bad","url":"javascript:alert(1)"}])
  self.assertEqual(out["section_counts"]["roadmap"],0);self.assertEqual(out["decision_inbox"],[])
 def test_decision_scope_and_sources(self):
  p={"id":"1","name":"Demo"};d={"project_id":"1","id":"D1","question":"Approve change?","status":"proposed","source_url":"https://example.test/message"}
  out=compose(p,decisions=[d,{**d,"id":"D2","status":"approved"},{**d,"id":"D3","project_id":"2"},{**d,"id":"D4","source_url":""},d])
  self.assertEqual([x["id"] for x in out["decision_inbox"]],["D1"])
 def test_unsafe_links(self):
  for u in ["javascript:x","http://example.test","https://user:pass@example.test","https://example.test/\n","file:///tmp/a"]:self.assertIsNone(safe_url(u))
if __name__=="__main__":unittest.main()
