import tempfile,threading,json,urllib.request,urllib.error,unittest
from pathlib import Path
from http.server import ThreadingHTTPServer
from unittest.mock import patch
import server
class DecisionHttpTests(unittest.TestCase):
 def test_local_api_and_origin(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);store=root/".jarvis-control";store.mkdir()
   (store/"project-portfolio.json").write_text(json.dumps({"projects":[{"id":"1","name":"Synthetic"}]}))
   with patch.object(server,"ROOT",root), ThreadingHTTPServer(("127.0.0.1",0),server.Handler) as httpd:
    th=threading.Thread(target=httpd.serve_forever,daemon=True);th.start();base="http://127.0.0.1:"+str(httpd.server_port)
    def req(path,data=None,origin=None):
     headers={}
     if data is not None:headers["Content-Type"]="application/json"
     if origin is not None:headers["Origin"]=origin
     r=urllib.request.Request(base+path,data=None if data is None else json.dumps(data).encode(),headers=headers)
     try:
      with urllib.request.urlopen(r,timeout=5) as u:return u.status,u.read()
     except urllib.error.HTTPError as e:return e.code,e.read()
    try:
     status,b=req("/decision_center.js");self.assertEqual(status,200);self.assertIn(b"/api/decisions",b)
     d={"project_id":"1","question":"Demo?","source_url":"https://example.test/source","reason":"Owner required","options":["A","B"]}
     self.assertEqual(req("/api/decisions/create",d)[0],403)
     self.assertEqual(req("/api/decisions/create",d,"https://evil.test")[0],403)
     self.assertEqual(req("/api/decisions/create",dict(d,project_id="2"),base)[0],400)
     status,b=req("/api/decisions/create",d,base);self.assertEqual(status,200);x=json.loads(b)["decision"]
     self.assertEqual(req("/api/decisions/resolve",{"id":x["id"],"expected_revision":1,"status":"approved","choice":"A"},base)[0],200)
     status,b=req("/api/decisions");self.assertEqual(status,200);self.assertEqual(json.loads(b)["decisions"][0]["status"],"approved")
    finally:httpd.shutdown();th.join(5)
if __name__=="__main__":unittest.main()
