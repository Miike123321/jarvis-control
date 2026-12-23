import tempfile,unittest,json
from pathlib import Path
from project_actions import parse,execute
from project_checklist import Store
from dot_work_status import read
class ActionTests(unittest.TestCase):
 def test_direct_parse_and_followup(self):
  self.assertEqual(parse("только для этого проекта пока добавь вкладку Дизайны и подними их с миро!")["tab"],"designs")
  self.assertIsNone(parse("прочитай репозиторий и выпиши чеклист, создай раздел"))
  from cloud_project_ops import parse as cloud_parse
  self.assertEqual(cloud_parse("прочитай репозиторий и выпиши чеклист, создай раздел"),[{"kind":"review_checklist_sources"}])
  self.assertEqual(parse("записывай и делай",["прочитай репозиторий и выпиши чеклист"])["tab"],"checklist")
  self.assertEqual(parse("записывай и делай",["создай раздел Чек-лист"])["tab"],"checklist")
  self.assertIsNone(parse("можно ли добавить вкладку дизайны"))
 def test_add_persists_and_no_duplicate(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/"project-features.json";p.write_text(json.dumps({"projects":{"99":{"checklist":True,"designs":True}}}));p.chmod(0o600)
   a=parse("добавь пункт в чек-лист: проверить ТЗ")
   execute(d,"99",a,{});execute(d,"99",a,{})
   self.assertEqual(len(Store(d).view("99")["items"]),1)
   self.assertIsNone(execute(d,"98",a,{})["open_tab"])
 def test_dot_work_heartbeat(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/"dot-work-status.json";p.write_text(json.dumps({"updated_at":10,"expires_at":20,"active":[{"label":"synthetic task","status":"running"}]}));p.chmod(0o600)
   self.assertEqual(read(d,now=15)["active"],1);self.assertFalse(read(d,now=21)["known"])
if __name__=="__main__":unittest.main()
