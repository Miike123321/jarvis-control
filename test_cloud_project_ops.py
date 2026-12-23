import tempfile,unittest,time
from pathlib import Path
from contextlib import closing
from cloud_project_ops import CloudOps,parse
class Tests(unittest.TestCase):
 def test_command(self):
  self.assertEqual(parse("подними приоритет проекта до 80, и заполни карточку проекта полносьтю найди все что нужно в драйве и в миро"),[{"kind":"priority","value":80},{"kind":"refresh_sources"}])
  self.assertIsNone(parse("Как можно поменять приоритет до 80?"));self.assertIsNone(parse("Если надо, подними приоритет проекта до 80"));self.assertIsNone(parse("«поставь приоритет до 80»"))
  self.assertEqual(parse("Обнови карточку проекта из Drive и Miro"),[{"kind":"refresh_sources"}])
  with self.assertRaises(ValueError):parse("поставь приоритет до 100")
 def test_durable_claim(self):
  with tempfile.TemporaryDirectory() as d:
   s=CloudOps(Path(d)/"db")
   s.submit("18","NOVA","r","подними приоритет проекта до 80")
   s.submit("18","NOVA","r","подними приоритет проекта до 80")
   self.assertEqual(s.status(),{"queued":1})
   c=s.claim();self.assertEqual(c["ops"][0]["value"],80);self.assertIsNone(s.claim())
   s.ack(c["id"],c["token"],"done","Проверено H14 = 80")
   self.assertEqual(s.view("18")[0]["cloud_status"],"done");self.assertEqual(s.view("17"),[])
   with self.assertRaises(ValueError):s.ack(c["id"],c["token"],"done","again")
 def test_no_uncertain_repeat(self):
  with tempfile.TemporaryDirectory() as d:
   s=CloudOps(Path(d)/"db");s.submit("18","NOVA","r","Обнови карточку проекта из Drive и Miro");c=s.claim()
   with closing(s.db()) as db:db.execute("UPDATE cloud_ops SET lease=?",(time.time()-1,))
   self.assertIsNone(s.claim());self.assertEqual(s.status(),{"uncertain":1})
if __name__=="__main__":unittest.main()
