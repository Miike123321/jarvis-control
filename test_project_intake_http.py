import unittest,tempfile,json,threading,urllib.request,urllib.error
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
import server
from test_project_intake_runner import BRIEF
class IntakeHTTPTests(unittest.TestCase):
 def test_local_only_create_and_start(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);(root/".jarvis-control").mkdir()
   with patch.object(server,"ROOT",root),patch("server.project_intake_runner.IntakeService.kick"),ThreadingHTTPServer(("127.0.0.1",0),server.Handler) as h:
    th=threading.Thread(target=h.serve_forever,daemon=True);th.start();base="http://127.0.0.1:"+str(h.server_port)
    def req(path,data=None,origin=True):
     headers={}
     if data is not None:
      headers["Content-Type"]="application/json"
      if origin:headers["Origin"]=base
     r=urllib.request.Request(base+path,data=None if data is None else json.dumps(data).encode(),headers=headers)
     try:
      with urllib.request.urlopen(r,timeout=5) as u:return u.status,json.load(u) if path.startswith("/api/") else u.read()
     except urllib.error.HTTPError as e:
      try:return e.code,e.read()
      finally:e.close()
    try:
     self.assertEqual(req("/api/project-intake")[1]["runs"],[])
     self.assertEqual(req("/project_intake_ui.js")[0],200)
     self.assertEqual(req("/api/project-intake/create",{"id":"demo","brief":BRIEF},False)[0],403)
     code,body=req("/api/project-intake/create",{"id":"demo","brief":BRIEF});self.assertEqual(code,200);rev=body["run"]["plan"]["revision"]
     self.assertEqual(req("/api/project-intake/start",{"id":"demo","revision":"bad"})[0],400)
     self.assertEqual(req("/api/project-intake/start",{"id":"demo","revision":rev})[0],200)
     self.assertEqual(req("/api/project-intake? id=demo".replace(" ",""))[1]["run"]["phase"],"running")
     self.assertEqual(req("/api/project-intake/accept",{"id":"demo","revision":rev,"result_digest":"bad"})[0],400)
    finally:h.shutdown();th.join(5)
if __name__=="__main__":unittest.main()
