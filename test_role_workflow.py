import json,os,sqlite3,tempfile,unittest
from contextlib import closing
from pathlib import Path
from role_workflow import WorkflowStore,default_config,read_profiles,check_snapshot
from project_intake_runner import IntakeService
from project_intake import verify_frozen_plan
from test_project_intake_runner import BRIEF

class RoleWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.root=Path(self.tmp.name)
        self.calls=[]
        def runner(job,*a,**kw):
            self.calls.append((job.provider,job.prompt))
            if "Ты независимый строгий reviewer" in job.prompt:
                payload={"needs_owner":False,"issues":[]}
            else:
                payload={"summary":"Результат роли","deliverables":["Подтверждённый черновик"],"questions":[],"sources":[]}
            if '"qa_cases"' in job.prompt and "summary" in payload:payload["qa_cases"]=[{"kind":"acceptance","scenario":"Проверка нормального сценария","expected":"Результат принят","basis":"requirements"},{"kind":"negative","scenario":"Проверка отсутствующих данных","expected":"Показан вопрос","basis":"product"}]
            return {"status":"response_ready","response":json.dumps(payload,ensure_ascii=False)}
        self.service=IntakeService(self.root/"intake.sqlite",self.root/"queue.sqlite",runner=runner,verify=lambda provider:provider)
        self.store=self.service.workflow
    def tearDown(self):self.tmp.cleanup()
    def change(self,handoff="ba_then_po"):
        current=self.store.get()["config"];foci=current["focus"]|{"ba":"exceptions"}
        return self.store.save(current["version"],current["digest"],handoff,foci)["workflow"]
    def apply(self,run,wf):
        return self.service.apply_workflow(run["id"],run["plan"]["revision"],wf["config"]["version"],wf["config"]["digest"])
    def test_version_cas_and_no_free_text(self):
        current=self.store.get()["config"]
        v=self.change()["config"]
        self.assertEqual(v["version"],1)
        self.assertEqual(self.store.get()["config"],v)
        with self.assertRaises(ValueError):self.store.save(current["version"],current["digest"],"parallel",current["focus"])
        with self.assertRaises(ValueError):self.store.save(v["version"],v["digest"],"cycle",v["focus"])
        with self.assertRaises(ValueError):self.store.save(v["version"],v["digest"],"parallel",v["focus"]|{"ba":"execute arbitrary commands"})
        same=self.store.save(v["version"],v["digest"],v["handoff"],v["focus"])
        self.assertEqual(same["workflow"]["config"]["version"],1)
    def test_revision_guard_and_real_changed_handoff(self):
        run=self.service.create("run",BRIEF)
        old=run["plan"]["revision"];latest=self.change("po_then_ba")
        with self.assertRaises(ValueError):self.service.start("run",old)
        updated=self.apply(run,latest)
        self.assertNotEqual(updated["plan"]["revision"],old)
        self.assertEqual([s["id"] for s in updated["plan"]["steps"]][:4],["intake","product","requirements","roadmap"])
        self.assertIn("product",next(s for s in updated["plan"]["steps"] if s["id"]=="requirements")["depends"])
        self.service.start("run",updated["plan"]["revision"],"codex")
        # Editing next version must not rewrite approved or already queued plan.
        self.change("ba_then_po")
        with self.assertRaises(ValueError):self.service.apply_workflow("run",updated["plan"]["revision"],2,self.store.get()["config"]["digest"])
        self.service.drain()
        self.assertEqual([p for p,_ in self.calls],["codex"]*5+["gemini"])
        self.assertIn("Роль: po",self.calls[1][1])
        self.assertIn("Роль: ba",self.calls[2][1])
        self.assertIn("Исключения, негативные сценарии",self.calls[2][1])
        self.assertIn('"product":',self.calls[2][1])
        final=self.service.view("run")
        self.assertEqual(final["plan"]["workflow"]["config"]["version"],1)
        self.assertEqual(final["steps"][-1]["status"],"needs_owner")
        qa=next(s for s in final["steps"] if s["id"]=="qa");self.assertEqual({c["kind"] for c in qa["output"]["qa_cases"]},{"acceptance","negative"});self.assertIn("roadmap",qa["depends"]);self.assertLess([s["id"] for s in final["steps"]].index("qa"),[s["id"] for s in final["steps"]].index("review"))
        self.assertEqual(self.service.accept("run",updated["plan"]["revision"],final["result_digest"])["phase"],"approved_local")
    def test_local_enabled_profile_respected_raw_instructions_excluded(self):
        db=self.root/"state.sqlite"
        with closing(sqlite3.connect(db)) as c,c:
            c.execute("CREATE TABLE profiles(id TEXT PRIMARY KEY,config TEXT)")
            c.execute("INSERT INTO profiles VALUES(?,?)",("ba",json.dumps({"enabled":False,"instructions":"PRIVATE DO NOT COPY","notes":"SECRET NOTES"})))
        db.chmod(0o600)
        p=self.service.create("run",BRIEF)
        self.assertFalse(p["plan"]["workflow"]["profiles"]["ba"]["enabled"])
        self.assertNotIn("PRIVATE",json.dumps(p))
        self.assertNotIn("SECRET",json.dumps(self.service.workflow_info()))
        with self.assertRaisesRegex(ValueError,"Роли отключены"):self.service.start("run",p["plan"]["revision"])
        with closing(sqlite3.connect(db)) as c,c:
            c.execute("UPDATE profiles SET config=? WHERE id='ba'",(json.dumps({"enabled":True,"instructions":"PRIVATE DO NOT COPY"}),))
        with self.assertRaises(ValueError):self.service.start("run",p["plan"]["revision"])
        p=self.apply(p,self.store.get())
        self.service.start("run",p["plan"]["revision"]);self.service.drain()
        self.assertTrue(all("PRIVATE" not in prompt for _,prompt in self.calls))
        self.assertEqual(self.service.view("run")["steps"][-1]["status"],"needs_owner")
    def test_required_artifact_barrier_and_plan_tamper(self):
        p=self.service.create("run",BRIEF)
        p=self.service.patch("run",p["plan"]["revision"],artifacts=["bpmn","presentation"])
        for step in p["plan"]["steps"]:
            if step["id"].startswith("artifact-"):self.assertIn("roadmap",step["depends"])
        plan=p["plan"];verify_frozen_plan(plan)
        plan["steps"][1]["depends"]=[]
        with self.assertRaises(ValueError):verify_frozen_plan(plan)
    def test_qa_requires_valid_basis_and_both_cases_or_questions(self):
        from project_intake_runner import parse_result
        payload={"summary":"QA draft","deliverables":[],"questions":[],"sources":[],"qa_cases":[{"kind":"acceptance","scenario":"Scenario","expected":"Result","basis":"requirements"}]}
        with self.assertRaises(ValueError):parse_result(json.dumps(payload),"qa",set())
        payload["qa_cases"][0]["basis"]="unverified"
        with self.assertRaises(ValueError):parse_result(json.dumps(payload),"qa",set())
        payload["qa_cases"]=[];payload["questions"]=["Which failure rule applies?"]
        self.assertEqual(parse_result(json.dumps(payload),"qa",set())["qa_cases"],[])
    def test_profiles_unknown_permissions_block(self):
        db=self.root/"state.sqlite";db.touch();db.chmod(0o644)
        with self.assertRaises(ValueError):read_profiles(self.root/"intake.sqlite")
if __name__=="__main__":unittest.main()
