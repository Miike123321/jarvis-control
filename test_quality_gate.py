import unittest
from quality_gate import new_review,peer_result,revise,may_apply
class QualityTests(unittest.TestCase):
 def test_fact_without_sources_is_blocked(self):
  case=new_review("gemini","draft",[{"text":"Deadline tomorrow","status":"fact"}])
  self.assertEqual(case["status"],"local_blocked")
  self.assertFalse(may_apply(case,case["revision"],"owner-yes"))
 def test_cross_provider_and_revision_bound(self):
  case=new_review("gemini","draft",[{"text":"Try feature","status":"proposal"}])
  with self.assertRaises(ValueError):peer_result(case,"gemini",case["revision"],[])
  out=peer_result(case,"codex",case["revision"],[{"severity":"block","fragment":"Try","reason":"Missing evidence"}])
  self.assertEqual(out["status"],"needs_revision")
  fixed=revise(out,"draft v2",[{"text":"Try feature","status":"proposal"}])
  out2=peer_result(fixed,"codex",fixed["revision"],[{"severity":"block","fragment":"Try","reason":"Unresolved"}])
  self.assertEqual(out2["status"],"owner_decision");self.assertFalse(may_apply(out2,out2["revision"],"override"))
 def test_pass_and_owner_approval(self):
  case=new_review("codex","draft",[{"text":"Do X","status":"approved_requirement","source_url":"https://example.test/source","acceptance":"X observed"}])
  result=peer_result(case,"gemini",case["revision"],[])
  self.assertFalse(may_apply(result,result["revision"],""))
  self.assertTrue(may_apply(result,result["revision"],"approval-1"))
  self.assertFalse(may_apply(result,"old","approval-1"))
 def test_duplicate_claim(self):
  c={"text":"Same","status":"proposal"};case=new_review("gemini","draft",[c,c]);self.assertEqual(case["status"],"local_blocked")
if __name__=="__main__":unittest.main()
