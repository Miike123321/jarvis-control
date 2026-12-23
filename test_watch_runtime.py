import tempfile,unittest,time,json,hashlib,sqlite3,os,subprocess,sys
from pathlib import Path
from watch_runtime import WatchStore,read_allowed,classify
from watch_session_lock import bridge_access,watch_access,pause_requested
class WatchTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.p=Path(self.tmp.name);self.s=WatchStore(self.p/"watch.sqlite");self.allowed={"-1001234":"Test project"}
 def tearDown(self):self.tmp.cleanup()
 def event(self,id,text,chat="-1001234",mentioned=False,at=None):
  return self.s.ingest(self.allowed,chat,id,time.time() if at is None else at,text,mentioned=mentioned)
 def test_urgent_direct_once_and_incident_dedupe(self):
  text="Владелец, срочно подтверди перенос запуска магазина сегодня"
  self.assertEqual(self.event(1,text),"candidate");self.assertEqual(self.event(1,text),"duplicate")
  self.assertEqual(self.event(2,"Владелец, срочно подтверди перенос запуска магазина сегодня пожалуйста"),"incident_repeat")
  alerts=self.s.claim();self.assertEqual(len(alerts),1);self.assertEqual(alerts[0]["source_url"],"https://t.me/c/1234/1")
  self.s.ack(alerts[0]["id"],alerts[0]["token"],"sent");self.assertEqual(self.s.claim(),[]);self.assertEqual(self.s.status()["counts"]["sent"],1)
 def test_routine_other_scope_no_urgent_no_owner(self):
  for i,text in enumerate(["Ежедневный отчет: Владелец подтвердил","Владелец, не срочно подтверди перенос запуска","Срочно подтвердите перенос запуска", "Владелец, согласуй приглашение завтра","Владелец, срочно вопрос закрыт по переносу магазина"],1):self.assertIn(self.event(i,text),("ignore","review"),text)
  self.assertEqual(self.event(10,"Владелец, срочно подтвердить запуск магазина",chat="private"),"out_of_scope")
  self.assertEqual(self.s.claim(),[])
 def test_concrete_deadline_and_past_tense(self):
  self.assertEqual(self.event(1,"Владелец, согласуй перенос запуска через 20 минут"),"candidate")
  self.assertEqual(self.event(2,"Владелец, срочно согласовал перенос запуска магазина"),"review")
 def test_ambiguous_not_alert(self):
  self.assertEqual(self.event(1,"Владелец, срочно проблема запуска магазина"),"review")
  self.assertEqual(self.s.claim(),[]);self.assertEqual(self.s.status()["needs_context"],1)
 def test_claim_uncertain_does_not_duplicate(self):
  self.event(1,"Владелец, срочно согласуй перенос запуска магазина")
  a=self.s.claim()[0];self.s.ack(a["id"],a["token"],"uncertain");self.assertEqual(self.s.claim(),[])
  with self.assertRaises(ValueError):self.s.ack(a["id"],a["token"],"sent")
 def test_definite_rejection_can_retry_without_duplicate(self):
  self.event(1,"Владелец, срочно согласуй перенос запуска магазина")
  a=self.s.claim()[0];self.s.ack(a["id"],a["token"],"rejected");b=self.s.claim()[0];self.assertEqual(a["id"],b["id"]);self.assertNotEqual(a["token"],b["token"])
 def test_pause_and_old_messages(self):
  self.s.set_meta("enabled","0");self.assertEqual(self.event(1,"Владелец, срочно подтверди перенос магазина"),"paused")
  self.s.set_meta("enabled","1");self.assertEqual(self.event(2,"Владелец, срочно подтверди перенос магазина",at=time.time()-3600),"stale")
 def test_allowlist_hash_and_exclusion(self):
  chats=[{"id":-1001,"name":"Работа"},{"id":-1002,"name":"Исключено"}];(self.p/"config.json").write_text(json.dumps({"allowed":chats}));(self.p/"approved-allowlist.sha256").write_text(hashlib.sha256(json.dumps(sorted(x["id"] for x in chats),separators=(",",":")).encode("ascii")).hexdigest())
  scope,excluded=read_allowed(self.p);self.assertEqual(scope,{"-1001":"Работа"});self.assertEqual(excluded,1)
  chats.append({"id":-1003,"name":"Private"});(self.p/"config.json").write_text(json.dumps({"allowed":chats}))
  with self.assertRaises(ValueError):read_allowed(self.p)
 def test_incremental_collector_and_dedup(self):
  db=self.p/"collector.sqlite"
  with sqlite3.connect(db) as c:c.execute("create table messages(chat_id text,message_id integer,message_utc text,text text)")
  self.assertEqual(self.s.reconcile(db,self.allowed),0)
  from datetime import datetime,timezone
  date=datetime.now(timezone.utc).isoformat()
  with sqlite3.connect(db) as c:
   c.execute("insert into messages values(?,?,?,?)",("-1001234",1,date,"Владелец, срочно подтверди запуск магазина"))
   c.execute("insert into messages values(?,?,?,?)",("private",2,date,"Владелец, срочно подтверди другое"))
  self.assertEqual(self.s.reconcile(db,self.allowed),1);self.assertEqual(self.s.reconcile(db,self.allowed),0);self.assertEqual(len(self.s.claim()),1)
 def test_scrubs_secret(self):
  self.event(1,"Владелец, срочно утверди запуск магазина, token: abcde123456789abcdefghijk")
  self.assertNotIn("abcde123456789abcdefghijk",self.s.claim()[0]["excerpt"])
 def test_session_lock(self):
  with bridge_access(self.p):
   self.assertTrue(pause_requested(self.p))
   with watch_access(self.p) as acquired:self.assertFalse(acquired)
  self.assertFalse(pause_requested(self.p))
  with watch_access(self.p) as acquired:self.assertTrue(acquired)
if __name__=="__main__":unittest.main()
