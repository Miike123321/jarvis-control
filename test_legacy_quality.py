import tempfile,unittest
from pathlib import Path
from legacy_quality import execute,review
from quality_review import Gate
class Tests(unittest.TestCase):
 def test_cross_review_and_cached_result(self):
  calls=[]
  def run(spec,*a,**k):
   calls.append(spec.provider);return {"status":"response_ready","response":'{"needs_owner":false,"issues":[]}'}
  gate=Gate(runner=run,verify=lambda p:p)
  data={"id":"demo-1","author":"codex","instructions":"Prepare exact draft","context":"Source states no approval.","candidate":"Budget not approved.","claims":[]}
  with tempfile.TemporaryDirectory() as d:
   r=execute(Path(d),data,gate=gate);self.assertTrue(r["approved"]);self.assertTrue(r["requires_owner_approval"])
   self.assertTrue(execute(Path(d),data,gate=gate)["approved"]);self.assertEqual(calls,["gemini"])
 def test_unverified_claim_blocks(self):
  d={"id":"demo","author":"codex","instructions":"Write","context":"Source unknown","candidate":"Fact","claims":[{"text":"Fact","status":"fact"}]}
  self.assertFalse(review(d)["approved"])
if __name__=="__main__":unittest.main()
