import tempfile,threading,json,urllib.request,urllib.error,unittest
from pathlib import Path
from http.server import ThreadingHTTPServer
from unittest.mock import patch
import server
class ChatHttpTests(unittest.TestCase):
 def test_local_project_scope_and_queue(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);p=root/".jarvis-control";p.mkdir();(p/"project-portfolio.json").write_text(json.dumps({"projects":[{"id":"1","name":"Synthetic"},{"id":"2","name":"Other"}]}))
   with patch.object(server,"ROOT",root),patch("server.portfolio_discussions.read",return_value={"projects":{}}),patch("server.project_chat.ProjectChat.kick"),ThreadingHTTPServer(("127.0.0.1",0),server.Handler) as h:
    t=threading.Thread(target=h.serve_forever,daemon=True);t.start();base="http://127.0.0.1:"+str(h.server_port)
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
     status,raw=req("/project_chat_ui.js");self.assertEqual(status,200);self.assertIn(b"/api/project-chat",raw)
     d={"project_id":"1","request_id":"synthetic-1","message":"change scope?"}
     self.assertEqual(req("/api/project-chat",d,False)[0],403)
     self.assertEqual(req("/api/project-chat",dict(d,project_id="9"))[0],400)
     self.assertEqual(req("/api/project-chat",d)[0],202);self.assertEqual(req("/api/project-chat",d)[0],202)
     self.assertEqual(len(req("/api/project-chat?project_id=1")[1]["messages"]),1)
     self.assertEqual(req("/api/project-chat?project_id=2")[1]["messages"],[])
    finally:h.shutdown();t.join(5)
if __name__=="__main__":unittest.main()
