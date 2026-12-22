import unittest
from dataclasses import replace
from watch_triage import WatchSignal,triage,incident_repeat
class WatchTriageTests(unittest.TestCase):
 def setUp(self):
  self.s=WatchSignal("work-1","42","incident-1","blocked_decision",True,True)
  self.allowed={"work-1"}
 def test_urgent_owner_candidate(self):
  x=triage(self.s,self.allowed);self.assertEqual(x["decision"],"candidate");self.assertEqual(x["idempotency_key"],"telegram:work-1:42")
 def test_not_my_issue_or_routine(self):
  for s in (replace(self.s,owner_required=False),replace(self.s,can_be_handled_by_others=True),replace(self.s,kind="routine"),replace(self.s,excluded_report=True),replace(self.s,chat_id="private-2"),replace(self.s,resolved=True)):
   self.assertEqual(triage(s,self.allowed)["decision"],"ignore")
 def test_ambiguous_and_nonurgent(self):
  self.assertEqual(triage(replace(self.s,kind="unknown"),self.allowed)["decision"],"review")
  self.assertEqual(triage(replace(self.s,urgent=False),self.allowed)["decision"],"ignore")
 def test_near_deadline(self):
  self.assertEqual(triage(replace(self.s,kind="deadline",urgent=False,minutes_to_deadline=30),self.allowed)["decision"],"candidate")
  self.assertEqual(triage(replace(self.s,kind="deadline",urgent=False,minutes_to_deadline=float("nan")),self.allowed)["decision"],"ignore")
 def test_repeat_only_material_change(self):
  self.assertFalse(incident_repeat(self.s,self.s))
  self.assertFalse(incident_repeat(replace(self.s,message_id="43"),self.s))
  self.assertTrue(incident_repeat(replace(self.s,message_id="43",severity=3),self.s))
  self.assertTrue(incident_repeat(replace(self.s,message_id="44",minutes_to_deadline=10),replace(self.s,minutes_to_deadline=35)))
if __name__=="__main__":unittest.main()
