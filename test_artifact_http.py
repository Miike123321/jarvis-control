import tempfile,threading,unittest,json,urllib.request,urllib.error,time
from pathlib import Path
from http.server import ThreadingHTTPServer
from unittest.mock import patch
import server
from artifact_export import ArtifactService
from storyboard import Storyboards
from project_chat import local_db
from test_artifact_export import FakeDrive
class ExportHttpTests(unittest.TestCase):
 def test_create_approved_download_and_publish_explicit(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);state=root/".jarvis-control";state.mkdir();store=Storyboards(local_db(state/"pm-decisions.sqlite"));d=store.create("1","Demo",[{"title":"Test","content":"Start End","visual":"Start → End"}]);store.approve(d["id"],1)
   fake=FakeDrive()
   def service(*a,**k):
    s=ArtifactService(*a,**k,layout=lambda slides:{x["id"]:{"kind":"flow","labels":["Start","End"]} for x in slides},drive=lambda:fake);s.deps=(Path(__file__).with_name("artifact_deps") if Path(__file__).with_name("artifact_deps").is_dir() else Path(__file__).resolve().parent.parent/".jarvis-control"/"artifact_deps");return s
   with patch.object(server,"ROOT",root),patch("server.artifact_export.ArtifactService",side_effect=service),ThreadingHTTPServer(("127.0.0.1",0),server.Handler) as h:
    th=threading.Thread(target=h.serve_forever,daemon=True);th.start();base="http://127.0.0.1:"+str(h.server_port)
    def req(path,data=None,origin=True):
     headers={}
     if data is not None:
      headers["Content-Type"]="application/json"
      if origin:headers["Origin"]=base
     r=urllib.request.Request(base+path,data=None if data is None else json.dumps(data).encode(),headers=headers)
     try:
      with urllib.request.urlopen(r,timeout=10) as u:return u.status,u.read(),dict(u.headers)
     except urllib.error.HTTPError as e:
      try:return e.code,e.read(),dict(e.headers)
      finally:e.close()
    try:
     args={"project_id":"1","id":d["id"],"revision":1,"selected":[d["slides"][0]["id"]]}
     self.assertEqual(req("/api/artifacts/storyboard",args,False)[0],403)
     code,body,_=req("/api/artifacts/storyboard",args);self.assertEqual(code,200);id=json.loads(body)["artifact"]["id"]
     for i in range(40):
      rows=json.loads(req("/api/artifacts?scope=project:1")[1])["artifacts"]
      if rows[0]["state"]=="ready":break
      time.sleep(.2)
     self.assertEqual(rows[0]["state"],"ready");self.assertEqual(fake.calls,0)
     self.assertEqual(req("/api/artifacts/file?scope=project:2&id="+id)[0],400)
     code,raw,head=req("/api/artifacts/file?scope=project:1&id="+id);self.assertEqual(code,200);self.assertTrue(raw.startswith(b"PK"));self.assertIn("attachment",head["Content-Disposition"])
     self.assertEqual(req("/api/artifacts/publish",{"scope":"project:1","id":id},False)[0],403)
     self.assertEqual(json.loads(req("/api/artifacts/publish",{"scope":"project:1","id":id})[1])["artifact"]["cloud_state"],"verified")
     self.assertEqual(fake.calls,1)
    finally:h.shutdown();th.join(5)
if __name__=="__main__":unittest.main()
