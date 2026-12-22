import http.client,json,tempfile,threading,unittest
from pathlib import Path
from gateway_keys import GatewayKeys
from gateway_mock import create_mock_server
class GatewayMockTest(unittest.TestCase):
 def test_auth_route_rate_revoke(self):
  with tempfile.TemporaryDirectory() as d:
   keys=GatewayKeys(Path(d)/"private.sqlite");k=keys.issue("synthetic",["codex/mock"],per_minute=2)
   with create_mock_server(keys) as s:
    t=threading.Thread(target=s.serve_forever,daemon=True);t.start()
    def req(tok=None,model="codex/mock",host=None):
     c=http.client.HTTPConnection("127.0.0.1",s.server_port,timeout=5);h={"Content-Type":"application/json"}
     if tok:h["Authorization"]="Bearer "+tok
     if host:h["Host"]=host
     c.request("POST","/v1/chat/completions",json.dumps({"model":model,"messages":[{"role":"user","content":"synthetic"}]}),h);r=c.getresponse();out=(r.status,json.loads(r.read()));c.close();return out
    try:
     self.assertEqual(req()[0],401)
     self.assertEqual(req(k["key"],"gemini/mock")[0],403)
     self.assertEqual(req(k["key"],host="external.invalid")[0],403)
     status,p=req(k["key"]);self.assertEqual(status,200);self.assertTrue(p["jarvis_mock"])
     self.assertEqual(req(k["key"])[0],200);self.assertEqual(req(k["key"])[0],429)
     keys.revoke(k["id"]);self.assertEqual(req(k["key"])[0],401)
    finally:s.shutdown();t.join(5)
if __name__=="__main__":unittest.main()
