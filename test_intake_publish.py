import unittest,tempfile,json
from pathlib import Path
from project_intake_runner import IntakeService
from intake_publish import queue,prepare,status
from cloud_project_ops import CloudOps
class Tests(unittest.TestCase):
 def test_register_explicit_approved_only(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d)
   def fake(job,*a,**k):
    r={"needs_owner":False,"issues":[]} if "Ты независимый строгий reviewer" in job.prompt else {"summary":"Synthetic","deliverables":["Synthetic result"],"questions":[],"sources":[]}
    if '"qa_cases"' in job.prompt and "summary" in r:r["qa_cases"]=[{"kind":"acceptance","scenario":"Проверка нормального сценария","expected":"Результат принят","basis":"requirements"},{"kind":"negative","scenario":"Проверка отсутствующих данных","expected":"Показан вопрос","basis":"product"}]
    return {"status":"response_ready","response":json.dumps(r)}
   s=IntakeService(root/"intake.sqlite",root/"unused.sqlite",runner=fake,verify=lambda r:r)
   v=s.create("demo","Название: NOVA\nПроблема: поиск\nЦель: быстрый поиск\nВладелец: PO\nВходит: поиск\nНе входит: рассылки")
   rev=v["plan"]["revision"]
   with self.assertRaises(ValueError):queue(root,"demo",rev,"wrong",s)
   s.start("demo",rev);s.drain();v=s.view("demo")
   with self.assertRaises(ValueError):queue(root,"demo",rev,v["result_digest"],s)
   v=s.accept("demo",rev,v["result_digest"])
   x=queue(root,"demo",rev,v["result_digest"],s);self.assertEqual(x["status"],"queued")
   queue(root,"demo",rev,v["result_digest"],s);q=CloudOps(root/"cloud-project-ops.sqlite");self.assertEqual(q.status(),{"queued":1})
   claim=q.claim();self.assertEqual(claim["source"],"owner_local_intake")
   packet=prepare(root,claim["id"],claim["token"]);self.assertEqual(packet["packet"]["phase"],"approved_local")
   q.checkpoint(claim["id"],claim["token"],{"project_id":"123","passport_url":"https://docs.google.com/document/d/synthetic_example/edit"})
   self.assertEqual(prepare(root,claim["id"],claim["token"])["checkpoint"]["project_id"],"123")
   q.ack(claim["id"],claim["token"],"done","Synthetic success only")
   self.assertEqual(status(root,"demo",v["result_digest"])["status"],"done")
if __name__=="__main__":unittest.main()
