import unittest,tempfile
from pathlib import Path
from route_policy import choose,Routes
class Tests(unittest.TestCase):
 def test_routes(self):
  ctx={"priority":80,"registry_read_at":"2026-12-23","owner":"Уточнить"}
  self.assertEqual(choose("какой приоритет проекта?",ctx)[0],"direct");self.assertIn("80",choose("какой приоритет проекта?",ctx)[2])
  self.assertEqual(choose("что осталось?",ctx)[0],"qwen")
  self.assertEqual(choose("подготовь ТЗ",ctx)[0],"codex")
  self.assertEqual(choose("подними приоритет проекта до 80",ctx)[0],"cloud")
  self.assertEqual(choose("кто заказчик?",ctx)[0],"direct")
 def test_metrics_no_fake_cost(self):
  with tempfile.TemporaryDirectory() as d:
   r=Routes(Path(d));r.record("id","18","qwen","summary");r.record("id","18","qwen","summary")
   self.assertEqual(r.metrics()["routes_24h"],{"qwen":1})
if __name__=="__main__":unittest.main()
