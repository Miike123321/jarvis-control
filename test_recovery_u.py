import tempfile,unittest
from pathlib import Path
from recovery_u import cycle,initial,read_status,save,queue_request,claim_request,finish_request,RequestConflict
class RecoveryTests(unittest.TestCase):
 def setUp(self):self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.actions=[]
 def tearDown(self):self.tmp.cleanup()
 def run_cycle(self,prior=None,now=100,obs=None,ls="loaded",active=False,dry=False,manual=None):
  return cycle(self.root,prior or initial(),now=now,observe=lambda r:(obs or {"gateway":("failed","HTTP")},{}),launch=lambda s:ls,active=lambda r,pending:active,repair=lambda s,t:self.actions.append((s,t)) or True,dry=dry,manual=manual)
 def test_three_probes_backoff_and_recovery(self):
  a=self.run_cycle();b=self.run_cycle(a,130);c=self.run_cycle(b,160);self.assertEqual(self.actions,[("gateway","loaded")]);self.assertEqual(c["incidents"][0]["state"],"repairing")
  d=self.run_cycle(c,180);self.assertEqual(len(self.actions),1)
  e=self.run_cycle(d,220);self.assertEqual(len(self.actions),2)
  f=self.run_cycle(e,520);self.assertEqual(len(self.actions),3)
  g=self.run_cycle(f,1720);self.assertEqual(len(self.actions),3);self.assertEqual(g["incidents"][0]["state"],"blocked")
  h=self.run_cycle(g,1750,{"gateway":("healthy","HTTP")});self.assertEqual(h["incidents"][0]["state"],"recovered")
 def test_active_unknown_running_and_optional(self):
  for ls,active in (("running",True),("loaded",True),("loaded",None),("not_loaded",False)):
   a=self.run_cycle(ls=ls,active=active);b=self.run_cycle(a,130,ls=ls,active=active);self.run_cycle(b,160,ls=ls,active=active)
  self.assertEqual(self.actions,[])
  o={"chrome":("optional","on demand"),"google":("blocked","OAuth"),"quota":("unknown","reserve")}
  a=self.run_cycle(obs=o);self.assertEqual(a["incidents"][1]["state"],"blocked");self.assertTrue(a["incidents"][1]["requires_user"])
 def test_running_gateway_repair_but_not_unconfirmed_dc(self):
  a=self.run_cycle(ls="running");b=self.run_cycle(a,130,ls="running");self.run_cycle(b,160,ls="running")
  self.assertEqual(self.actions,[("gateway","running")])
  dc={"desktop-commander":("unknown","connection unconfirmed")}
  a=self.run_cycle(obs=dc,ls="running");b=self.run_cycle(a,130,dc,ls="running");self.run_cycle(b,160,dc,ls="running")
  self.assertEqual(len(self.actions),1)
 def test_control_repair_and_pause(self):
  obs={"control":("failed","HTTP")}
  a=self.run_cycle(obs=obs);b=self.run_cycle(a,130,obs);(self.root/"recovery-u.pause").touch();self.run_cycle(b,160,obs,ls="running");self.assertEqual(self.actions,[])
  (self.root/"recovery-u.pause").unlink();self.run_cycle(b,160,obs,ls="running");self.assertEqual(self.actions,[("control","running")])
 def test_private_status_stale(self):
  a=self.run_cycle();save(self.root,a);self.assertEqual(read_status(self.root,now=100)["state"],"online");self.assertEqual(read_status(self.root,now=300)["state"],"unknown")
 def blocked(self):
  a=self.run_cycle();b=self.run_cycle(a,130);c=self.run_cycle(b,160);d=self.run_cycle(c,220);e=self.run_cycle(d,520);f=self.run_cycle(e,1720);save(self.root,f);return f
 def test_manual_retry_dedupe_and_no_replay(self):
  f=self.blocked();self.assertEqual(len(self.actions),3);req={"id":"00000000-0000-0000-0000-000000000001","service":"gateway","action":"retry"}
  queue_request(self.root,req,1720)
  with self.assertRaises(RequestConflict):queue_request(self.root,req,1721)
  claimed=claim_request(self.root,1721);h=self.run_cycle(f,1721,manual=claimed)
  self.assertEqual(len(self.actions),4);self.assertEqual(h["incidents"][0]["state"],"repairing")
  finish_request(self.root,claimed,"Команда принята");self.assertEqual(read_status(self.root,now=1721)["request"]["state"],"done")
  self.assertIsNone(claim_request(self.root,1722))
 def test_manual_retry_keeps_busy_pause_auth_and_cooldown_guards(self):
  f=self.blocked();req={"service":"gateway","action":"retry"}
  for opts in ({"active":True},{"active":None},{"obs":{"gateway":("blocked","OAuth")}},{"obs":{"gateway":("unknown","no proof")}}):
   self.run_cycle(f,1721,manual=req,**opts)
  (self.root/"recovery-u.pause").touch();self.run_cycle(f,1721,manual=req);(self.root/"recovery-u.pause").unlink()
  f["incidents"][0]["next_retry"]=2000;self.run_cycle(f,1721,manual=req)
  self.assertEqual(len(self.actions),3)
 def test_check_queue_and_nonrepairable(self):
  d=self.run_cycle(obs={"quota":("blocked","budget")});save(self.root,d);req={"id":"00000000-0000-0000-0000-000000000002","service":"quota","action":"retry"}
  with self.assertRaises(RequestConflict):queue_request(self.root,req,100)
  req["action"]="check";queue_request(self.root,req,100);self.assertEqual(claim_request(self.root,101)["action"],"check")
  self.assertIsNone(claim_request(self.root,102))
if __name__=="__main__":unittest.main()
