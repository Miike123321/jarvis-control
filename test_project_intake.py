import unittest
from project_intake import build,authorize_plan
class IntakeTests(unittest.TestCase):
 def test_missing_fields_not_fabricated(self):
  d=build({"name":"Demo"})
  self.assertEqual(d["status"],"needs_input");self.assertGreater(len(d["missing_required"]),0);self.assertEqual(d["fields"]["deadline"],"")
  with self.assertRaises(ValueError):authorize_plan(d,d["revision"],"owner")
 def test_artifacts_only_when_relevant_and_approved(self):
  d=build({"name":"Demo","problem":"Old","goal":"New","owner":"Example","scope_in":"A","scope_out":"B","artifacts":["bpmn","presentation","bpmn"],"sources":["https://example.test/source","javascript:x"]})
  self.assertEqual(d["status"],"ready_for_owner_review");self.assertEqual(d["proposed_artifacts"],["bpmn","presentation"]);self.assertEqual(len(d["sources"]),1)
  self.assertEqual([x["role"] for x in d["steps"] if x["id"]=="artifact-bpmn"],["ba"])
  with self.assertRaises(ValueError):authorize_plan(d,"old","owner")
  with self.assertRaises(ValueError):authorize_plan(d,d["revision"],"")
  tampered={**d,"fields":{**d["fields"],"scope_in":"different"}}
  with self.assertRaises(ValueError):authorize_plan(tampered,d["revision"],"owner")
  self.assertEqual(authorize_plan(d,d["revision"],"approval-1")["status"],"approved_for_execution")
if __name__=="__main__":unittest.main()
