import tempfile,unittest,sqlite3,json,hashlib
from pathlib import Path
from friday_bot import eligible,matches,Session,respond
class T(unittest.TestCase):
 def test_owner_gate(self):
  u={"message":{"chat":{"type":"private","id":20},"from":{"id":20},"text":"hi"}}
  self.assertTrue(eligible(u,20));self.assertFalse(eligible(u,21))
  u["message"]["chat"]["type"]="group";self.assertFalse(eligible(u,20))
 def test_collector_scope(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d);allowed=[{"id":123,"name":"Work"},{"id":456,"name":"Excluded"}]
   (p/"config.json").write_text(json.dumps({"allowed":allowed}));(p/"approved-allowlist.sha256").write_text(hashlib.sha256(json.dumps([123,456],separators=(",",":")).encode()).hexdigest())
   with sqlite3.connect(p/"sync.sqlite3") as c:
    c.execute("CREATE TABLE messages(chat_id TEXT,message_id INTEGER,message_utc TEXT,chat_name TEXT,text TEXT)")
    for id,text in [(123,"Проект NOVA работает"),(456,"NOVA excluded secret"),(789,"NOVA personal")]:c.execute("INSERT INTO messages VALUES(?,1,'2099-01-01T00:00:00Z','Work',?)",(str(id),text))
   self.assertEqual(len(matches(p,"NOVA")),1);self.assertNotIn("secret",str(matches(p,"NOVA")))
 def test_dedup_and_history(self):
  with tempfile.TemporaryDirectory() as d:
   s=Session(Path(d)/"s.sqlite");self.assertTrue(s.take(1));self.assertFalse(s.take(1));self.assertTrue(s.take(2))
   class Fake:
    def answer(self,*a):return "OK"
   self.assertEqual(respond("Привет",s,Fake(),Path(d)),"OK");self.assertEqual(len(s.past()),2);respond("/clear",s,Fake(),Path(d));self.assertFalse(s.past())
if __name__=="__main__":unittest.main()
