import hashlib,json,tempfile,unittest,shutil
from pathlib import Path
from unittest.mock import patch
from artifact_export import ArtifactService,DriveAdapter,DriveAuthError,validate_layouts
from storyboard import Storyboards
from project_chat import local_db
class FakeDrive:
    def __init__(self):self.calls=0;self.known=None;self.fail=None
    def find(self,*a):
        if self.fail=="auth":raise DriveAuthError("Need auth")
        return self.known
    def upload(self,id,kind,title,path):
        self.calls+=1
        if self.fail=="lost":raise TimeoutError("ambiguous")
        if self.fail=="late_auth":raise DriveAuthError("auth after upload")
        self.known={"id":"drive-123","url":"https://docs.google.com/presentation/d/drive-123/edit"};return self.known
    def close(self):pass
class ExportTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.store=Storyboards(local_db(self.root/"pm-decisions.sqlite"));self.drive=FakeDrive()
        deps=(Path(__file__).with_name("artifact_deps") if Path(__file__).with_name("artifact_deps").is_dir() else Path(__file__).resolve().parent.parent/".jarvis-control"/"artifact_deps")
        self.s=ArtifactService(self.root,layout=lambda slides:{x["id"]:{"kind":"flow","labels":["Запрос","Ответ"]} for x in slides},drive=lambda:self.drive)
        self.s.deps=deps
        self.d=self.store.create("1","NOVA",[{"title":"Тест","content":"Запрос → Ответ","visual":"Запрос → Ответ","sources":[]}])
    def tearDown(self):self.tmp.cleanup()
    def make(self):
        self.store.approve(self.d["id"],1);v=self.s.storyboard("1",self.d["id"],1,[self.d["slides"][0]["id"]]);self.s.drain();return self.s.view("project:1",v["id"])
    def test_approval_and_native_file(self):
        with self.assertRaises(ValueError):self.s.storyboard("1",self.d["id"],1,[self.d["slides"][0]["id"]])
        with self.assertRaises(KeyError):self.s.storyboard("2",self.d["id"],1,[self.d["slides"][0]["id"]])
        v=self.make();self.assertEqual(v["state"],"ready")
        raw,mime,name=self.s.download("project:1",v["id"]);self.assertEqual(hashlib.sha256(raw).hexdigest(),v["sha256"])
        self.assertTrue(name.endswith(".pptx"));self.assertEqual(v["cloud_state"],"not_sent")
        self.assertEqual(self.s.storyboard("1",self.d["id"],1,[self.d["slides"][0]["id"]])["id"],v["id"])
        with self.assertRaises(KeyError):self.s.download("project:2",v["id"])
    def test_cloud_requires_explicit_and_no_duplicate(self):
        v=self.make();self.assertEqual(self.drive.calls,0)
        self.drive.fail="auth";self.assertEqual(self.s.publish("project:1",v["id"])["cloud_state"],"auth_required")
        self.drive.fail=None;self.assertEqual(self.s.publish("project:1",v["id"])["cloud_state"],"verified")
        self.assertEqual(self.s.publish("project:1",v["id"])["cloud_state"],"verified");self.assertEqual(self.drive.calls,1)
    def test_ambiguous_upload_never_retries(self):
        v=self.make();self.drive.fail="lost";self.assertEqual(self.s.publish("project:1",v["id"])["cloud_state"],"needs_check")
        self.drive.fail=None;self.s.publish("project:1",v["id"]);self.assertEqual(self.drive.calls,1)
        self.drive.known={"id":"drive-123","url":"https://docs.google.com/presentation/d/drive-123/edit"}
        self.assertEqual(self.s.publish("project:1",v["id"],check_only=True)["cloud_state"],"verified");self.assertEqual(self.drive.calls,1)
    def test_late_auth_does_not_retry(self):
        v=self.make();self.drive.fail="late_auth";self.assertEqual(self.s.publish("project:1",v["id"])["cloud_state"],"needs_check")
        self.drive.fail=None;self.s.publish("project:1",v["id"]);self.assertEqual(self.drive.calls,1)
    def test_upload_uses_verified_bytes(self):
        v=self.make();expected=self.s.download("project:1",v["id"])[0]
        def upload(id,kind,title,content):
            self.assertEqual(content,expected);return {"id":"drive-123","url":"https://docs.google.com/presentation/d/drive-123/edit"}
        self.drive.upload=upload;self.assertEqual(self.s.publish("project:1",v["id"])["cloud_state"],"verified")
    def test_stale_revision_cannot_upload(self):
        v=self.make();self.store.edit_slide(self.d["id"],self.d["slides"][0]["id"],1,{"content":"Changed"})
        with self.assertRaises(ValueError):self.s.publish("project:1",v["id"])
        self.assertEqual(self.drive.calls,0)
    def test_visual_gate_requires_peer_after_local_validation(self):
        from artifact_export import propose_layouts
        sl=self.d["slides"];candidate=json.dumps({"layouts":[{"id":sl[0]["id"],"kind":"flow","labels":["Запрос","Ответ"]}]},ensure_ascii=False)
        calls=[]
        def runner(job,*a,**k):
            calls.append(job.provider)
            return {"status":"response_ready","response":candidate if job.provider=="codex" else json.dumps({"needs_owner":False,"issues":[]})}
        layouts,audit=propose_layouts(sl,runner=runner,verify=lambda p:p,return_quality=True)
        self.assertEqual(audit["status"],"passed");self.assertEqual(calls,["codex","gemini"]);self.assertEqual(layouts[sl[0]["id"]]["kind"],"flow")
    def test_visual_validation(self):
        sl=self.d["slides"]
        good={"layouts":[{"id":sl[0]["id"],"kind":"flow","labels":["Запрос","Ответ"]}]};self.assertEqual(validate_layouts(good,sl)[sl[0]["id"]]["kind"],"flow")
        good["layouts"][0]["labels"]=["Запрос","400%"]
        with self.assertRaises(ValueError):validate_layouts(good,sl)
    def test_native_docx_from_approved_intake(self):
        from project_intake_runner import IntakeService
        def fake(job,*a,**k):
            d={"needs_owner":False,"issues":[]} if "Ты независимый строгий reviewer" in job.prompt else {"summary":"Draft","deliverables":["Example"],"questions":[],"sources":[]}
            if '"qa_cases"' in job.prompt and "summary" in d:d["qa_cases"]=[{"kind":"acceptance","scenario":"Проверка нормального сценария","expected":"Результат принят","basis":"requirements"},{"kind":"negative","scenario":"Проверка отсутствующих данных","expected":"Показан вопрос","basis":"product"}]
            return {"status":"response_ready","response":json.dumps(d)}
        s=IntakeService(self.root/"intake.sqlite",self.root/"intake-queue.sqlite",runner=fake,verify=lambda r:r)
        v=s.create("intake1","Название: NOVA\nПроблема: Долгий поиск\nЦель: Ответ\nВладелец: PO\nВходит: Поиск\nНе входит: Заявки")
        s.start("intake1",v["plan"]["revision"]);s.drain();v=s.view("intake1")
        with self.assertRaises(ValueError):self.s.intake("intake1",v["result_digest"],"docx")
        v=s.accept("intake1",v["plan"]["revision"],v["result_digest"]);ex=self.s.intake("intake1",v["result_digest"],"docx");self.s.drain();ex=self.s.view("intake:intake1",ex["id"])
        self.assertEqual(ex["state"],"ready");self.assertTrue(self.s.download("intake:intake1",ex["id"])[2].endswith(".docx"))
        from zipfile import ZipFile
        from io import BytesIO
        with ZipFile(BytesIO(self.s.download("intake:intake1",ex["id"])[0])) as z:self.assertIn("Сценарии QA".encode(),z.read("word/document.xml"))
if __name__=="__main__":unittest.main()
