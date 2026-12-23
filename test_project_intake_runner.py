import json,tempfile,unittest
from pathlib import Path
from project_intake_runner import IntakeService
BRIEF="Название: NOVA\nПроблема: долгий поиск\nЦель: быстрый поиск\nВладелец: PO\nВходит: поиск\nНе входит: рассылки"
class IntakeRunTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();p=Path(self.tmp.name);self.calls=[];self.fail=False;self.block_review=False
        def run(job,root,cli,subscription_verified):
            self.calls.append((job.provider,job.prompt))
            if self.fail:return {"status":"blocked"}
            if 'Ты независимый строгий reviewer' in job.prompt:
                data={"needs_owner":self.block_review,"issues":[{"severity":"block","fragment":"Критерий","reason":"Не хватает критерия"}] if self.block_review else []}
            else:
                data={"summary":"Локальный проектный результат","deliverables":["Результат"],"questions":[],"sources":[]}
                if '"graph"' in job.prompt:data["graph"]={"title":"Схема","nodes":[{"id":"a","kind":"start","label":"Start"}],"edges":[]}
                if '"qa_cases"' in job.prompt:data["qa_cases"]=[{"kind":"acceptance","scenario":"Проверка нормального сценария","expected":"Результат принят","basis":"requirements"},{"kind":"negative","scenario":"Проверка отсутствующих данных","expected":"Показан вопрос","basis":"product"}]
                if '"slides"' in job.prompt:data["slides"]=[{"title":"Слайд","content":"Текст","visual":"Схема","sources":[]}]
            return {"status":"response_ready","response":json.dumps(data,ensure_ascii=False)}
        self.s=IntakeService(p/"run.sqlite",p/"queue.sqlite",runner=run,verify=lambda r:r)
    def tearDown(self):self.tmp.cleanup()
    def start(self,artifacts=None):
        r=self.s.create("run-1",BRIEF)
        if artifacts:r=self.s.patch("run-1",r["plan"]["revision"],artifacts=artifacts)
        return self.s.start("run-1",r["plan"]["revision"])
    def test_missing_questions_and_approval(self):
        r=self.s.create("r","Новый проект, описание свободным текстом")
        self.assertEqual(len(r["plan"]["missing_required"]),6)
        with self.assertRaises(ValueError):self.s.start("r",r["plan"]["revision"])
        r2=self.s.patch("r",r["plan"]["revision"],{"name":"NOVA"})
        self.assertEqual(r2["plan"]["fields"]["name"],"NOVA")
        with self.assertRaises(ValueError):self.s.patch("r",r["plan"]["revision"],{"name":"wrong"})
        self.assertEqual(self.calls,[])
    def test_roles_dependencies_cross_provider_review_and_acceptance(self):
        r=self.start(["bpmn","presentation"]);revision=r["plan"]["revision"]
        self.s.start("run-1",revision);self.s.drain()
        final=self.s.view("run-1");self.assertEqual(len(self.calls),8)
        self.assertEqual(self.calls[-1][0],"gemini");self.assertTrue(all(x[0]=="codex" for x in self.calls[:-1]))
        self.assertEqual(final["steps"][-1]["status"],"needs_owner")
        self.assertEqual(final["steps"][0]["status"],"done")
        self.assertTrue(next(x for x in final["steps"] if x["id"]=="artifact-bpmn")["output"]["graph"]["nodes"])
        self.assertTrue(next(x for x in final["steps"] if x["id"]=="artifact-presentation")["output"]["slides"])
        self.assertIn("candidate",self.calls[-1][1])
        self.s.drain();self.assertEqual(len(self.calls),8)
        with self.assertRaises(ValueError):self.s.accept("run-1",revision,"wrong")
        self.assertEqual(self.s.accept("run-1",revision,final["result_digest"])["phase"],"approved_local")
    def test_peer_block_no_approval(self):
        r=self.start();self.block_review=True;self.s.drain();v=self.s.view("run-1")
        self.assertEqual(v["steps"][-1]["status"],"blocked")
        with self.assertRaises(ValueError):self.s.accept("run-1",r["plan"]["revision"],v["result_digest"])
    def test_review_repairs_packet_once_without_overwriting_original(self):
        r=self.start();counts={"review":0,"repair":0}
        def runner(job,*args,**kwargs):
            if "Ты независимый строгий reviewer" in job.prompt:
                counts["review"]+=1
                data={"needs_owner":False,"issues":[{"severity":"block","fragment":"Результат","reason":"Уточнить формулировку"}] if counts["review"]==1 else []}
            elif "Первый черновик и замечания" in job.prompt:
                counts["repair"]+=1
                data={k:{"summary":"Проверенная формулировка","deliverables":["Результат"],"questions":[],"sources":[]} for k in ("intake","requirements","product","roadmap","qa")}
                data["qa"]["qa_cases"]=[{"kind":"acceptance","scenario":"Проверка нормального сценария","expected":"Результат принят","basis":"requirements"},{"kind":"negative","scenario":"Проверка отсутствующих данных","expected":"Показан вопрос","basis":"product"}]
            else:
                data={"summary":"Исходная формулировка","deliverables":["Результат"],"questions":[],"sources":[]}
                if '"qa_cases"' in job.prompt:data["qa_cases"]=[{"kind":"acceptance","scenario":"Проверка нормального сценария","expected":"Результат принят","basis":"requirements"},{"kind":"negative","scenario":"Проверка отсутствующих данных","expected":"Показан вопрос","basis":"product"}]
            return {"status":"response_ready","response":json.dumps(data,ensure_ascii=False)}
        self.s.runner=runner;self.s.drain()
        v=self.s.view("run-1");self.assertEqual(v["steps"][-1]["status"],"needs_owner")
        self.assertEqual(counts,{"review":2,"repair":1})
        self.assertEqual(v["steps"][0]["output"]["summary"],"Проверенная формулировка")
        self.assertTrue(v["steps"][0]["revised_by_control"])
        self.assertEqual(self.s.results("run-1",r["plan"]["revision"])["intake"]["result"]["summary"],"Исходная формулировка")
    def test_reopen_and_new_revision_only(self):
        r=self.start();self.block_review=True;self.s.drain()
        d=self.s.reopen("run-1",r["plan"]["revision"])
        self.assertEqual(d["phase"],"draft");self.assertTrue(d["prior_review"]["issues"])
        with self.assertRaises(ValueError):self.s.start("run-1",d["plan"]["revision"])
        d=self.s.patch("run-1",d["plan"]["revision"],{"metric":"Время поиска измеряется в секундах"})
        self.block_review=False;self.s.start("run-1",d["plan"]["revision"]);self.s.drain()
        self.assertEqual(self.s.view("run-1")["steps"][-1]["status"],"needs_owner")
    def test_provider_failure_blocks_dependents_no_retry(self):
        self.start();self.fail=True;self.s.drain();self.s.drain();v=self.s.view("run-1")
        self.assertEqual(len(self.calls),1)
        self.assertEqual(v["steps"][0]["status"],"failed")
        self.assertTrue(all(x["status"] in ("blocked","waiting") for x in v["steps"][1:]))
    def test_atomic_result_and_queue_commit_failure(self):
        from unittest.mock import patch
        from durable_tasks import DurableTasks
        self.start()
        original=DurableTasks._event
        def fail_success(q,tid,kind,detail=None):
            if kind=="succeeded":raise RuntimeError("simulated crash at commit")
            return original(q,tid,kind,detail)
        with patch.object(DurableTasks,"_event",fail_success):self.s.drain()
        v=self.s.view("run-1")
        self.assertEqual(v["steps"][0]["status"],"failed")
        self.assertNotIn("output",v["steps"][0])
        self.assertEqual(self.s.results("run-1",v["plan"]["revision"]),{})
        self.assertEqual(len(self.calls),1)
    def test_no_fabricated_source(self):
        self.start();self.s.runner=lambda *a,**k:{"status":"response_ready","response":json.dumps({"summary":"Draft","deliverables":[],"questions":[],"sources":["https://fake.example"]})}
        self.s.drain();self.assertEqual(self.s.view("run-1")["steps"][0]["status"],"failed")
    def test_duplicate_request_and_no_cross_run(self):
        a=self.s.create("r",BRIEF)
        self.assertEqual(self.s.create("r",BRIEF)["plan"]["revision"],a["plan"]["revision"])
        with self.assertRaises(ValueError):self.s.create("r","Different")
        self.assertEqual(self.s.create("r2","Other")["plan"]["fields"]["name"],"")
        self.assertEqual(len(self.s.list()),2)
if __name__=="__main__":unittest.main()
