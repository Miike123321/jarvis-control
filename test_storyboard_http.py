import tempfile,threading,json,urllib.request,urllib.error,unittest
from pathlib import Path
from http.server import ThreadingHTTPServer
from unittest.mock import patch
import server
class StoryboardHttpTests(unittest.TestCase):
 def test_selected_slide_workflow_only_local(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);store=root/".jarvis-control";store.mkdir()
   (store/"project-portfolio.json").write_text(json.dumps({"projects":[{"id":"1","name":"Synthetic"}]}))
   with patch.object(server,"ROOT",root), ThreadingHTTPServer(("127.0.0.1",0),server.Handler) as httpd:
    th=threading.Thread(target=httpd.serve_forever,daemon=True);th.start();base="http://127.0.0.1:"+str(httpd.server_port)
    def req(path,data=None,origin=True):
     headers={}
     if data is not None:
      headers["Content-Type"]="application/json"
      if origin:headers["Origin"]=base
     r=urllib.request.Request(base+path,data=None if data is None else json.dumps(data).encode(),headers=headers)
     try:
      with urllib.request.urlopen(r,timeout=5) as u:return u.status,u.read()
     except urllib.error.HTTPError as e:
      try:return e.code,e.read()
      finally:e.close()
    def post(action,**v):
     status,b=req("/api/storyboards/"+action,dict(project_id="1",**v));return status,json.loads(b)
    try:
     status,raw=req("/storyboard_ui.js");self.assertEqual(status,200);self.assertIn(b"/api/storyboards",raw)
     self.assertEqual(req("/api/storyboards/create",{"project_id":"1"},False)[0],403)
     status,x=post("create",title="Synthetic",slides=[{"title":"A","content":"one"},{"title":"B","content":"two"}]);self.assertEqual(status,200);d=x["draft"]
     a,b=d["slides"]
     self.assertEqual(post("plan",id=d["id"],expected_revision=1,selected=[a["id"]])[0],400)
     status,x=post("edit",id=d["id"],slide_id=a["id"],expected_revision=1,patch={"content":"changed","visual":"chart"});self.assertEqual(status,200);d=x["draft"];self.assertEqual(d["slides"][1],b)
     status,x=post("append",id=d["id"],expected_revision=2,slide={"title":"C"});self.assertEqual(status,200);d=x["draft"];self.assertEqual(len(d["slides"]),3)
     self.assertEqual(post("approve",id=d["id"],expected_revision=3)[0],200)
     status,x=post("plan",id=d["id"],expected_revision=3,selected=[a["id"]]);self.assertEqual(status,200);self.assertEqual(x["plan"]["status"],"approved_plan_not_generated");self.assertEqual(len(x["plan"]["slides"]),1)
     self.assertEqual(req("/api/storyboards/get?project_id=2&id="+d["id"])[0],404)
    finally:httpd.shutdown();th.join(5)
if __name__=="__main__":unittest.main()
