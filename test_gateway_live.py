import json,tempfile,unittest,http.client,threading
from pathlib import Path
from gateway_live import Gateway,serve
class GatewayTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.calls=[]
  def runner(job,root,cli,subscription_verified):
   self.calls.append(job.provider);return {"status":"response_ready","response":"17","usage":{"input_tokens":10,"output_tokens":1}}
  self.g=Gateway(self.root,runner=runner,verify=lambda p:p)
  self.k=self.g.keys.issue("test",["codex/agent"],per_minute=5,expires_seconds=300)
  self.payload={"model":"codex/agent","messages":[{"role":"user","content":"8+9"}]}
 def tearDown(self):self.tmp.cleanup()
 def test_real_contract_and_idempotency(self):
  status,result=self.g.complete(self.k["key"],self.payload,"req-1");self.assertEqual(status,200);self.assertEqual(result["choices"][0]["message"]["content"],"17");self.assertEqual(self.calls,["codex"])
  self.assertEqual(self.g.complete(self.k["key"],self.payload,"req-1"),(status,result));self.assertEqual(self.calls,["codex"])
  other=self.payload|{"messages":[{"role":"user","content":"different"}]}
  self.assertEqual(self.g.complete(self.k["key"],other,"req-1")[0],409)
  self.g.keys.revoke(self.k["id"]);self.assertEqual(self.g.complete(self.k["key"],self.payload,"req-1")[0],401)
 def test_scope_and_blocked_no_paid_fallback(self):
  self.assertEqual(self.g.complete(self.k["key"],self.payload|{"model":"gemini/agent"})[0],403);self.assertEqual(self.calls,[])
  self.g.verify=lambda p:None;code,out=self.g.complete(self.k["key"],self.payload)
  self.assertEqual(code,503);self.assertTrue(out["error"]["no_paid_fallback"]);self.assertEqual(self.calls,[])
 def test_friday_explicit_scope_local_runner_no_cloud_usage(self):
  calls=[];self.g.friday_verify=lambda root:True
  def local(root,msgs):
   calls.append(msgs);return {"status":"response_ready","response":"17","usage":{"input_tokens":999,"output_tokens":999}}
  self.g.friday_runner=local
  payload=self.payload|{"model":"friday/agent"}
  self.assertEqual(self.g.complete(self.k["key"],payload)[0],403)
  k=self.g.keys.issue("local",["friday/agent"],per_minute=1)
  status,r=self.g.complete(k["key"],payload,"friday-1")
  self.assertEqual(status,200);self.assertTrue(r["jarvis_local_qwen"]);self.assertNotIn("jarvis_subscription_cli",r);self.assertNotIn("usage",r)
  self.assertEqual(calls,[payload["messages"]]);self.assertEqual(self.calls,[])
  self.assertEqual(self.g.complete(k["key"],payload,"friday-1"),(status,r))
  self.assertEqual(self.g.complete(k["key"],payload,"friday-2")[0],429)
  self.assertEqual(self.g.complete(k["key"],self.payload)[0],403)
  with self.g.db() as db:
   usage=json.loads(db.execute("SELECT usage FROM gateway_usage").fetchone()[0]);self.assertEqual(usage,{})
 def test_friday_unavailable_fails_closed(self):
  k=self.g.keys.issue("local",["friday/agent"])
  self.g.friday_verify=lambda root:False
  self.g.friday_runner=lambda *a: self.fail("must not run unverified local provider")
  self.g.verify=lambda *a:self.fail("must not call subscription route")
  code,r=self.g.complete(k["key"],self.payload|{"model":"friday/agent"})
  self.assertEqual(code,503);self.assertTrue(r["error"]["no_paid_fallback"])
  self.assertFalse(next(x for x in self.g.info()["routes"] if x["model"]=="friday/agent")["isolation_verified"])
 def test_friday_model_list_scope(self):
  key=self.g.keys.issue("local",["friday/agent"])["key"]
  with serve(self.root,0,self.g) as h:
   th=threading.Thread(target=h.serve_forever,daemon=True);th.start()
   try:
    c=http.client.HTTPConnection("127.0.0.1",h.server_port,timeout=5)
    c.request("GET","/v1/models",headers={"Authorization":"Bearer "+key})
    r=c.getresponse();self.assertEqual(r.status,200);self.assertEqual([m["id"] for m in json.loads(r.read())["data"]],["friday/agent"]);c.close()
   finally:h.shutdown();th.join(5)
 def test_http_local_only(self):
  with serve(self.root,0,self.g) as h:
   th=threading.Thread(target=h.serve_forever,daemon=True);th.start()
   def req(data=None,key=None,extra=None,path="/v1/chat/completions"):
    c=http.client.HTTPConnection("127.0.0.1",h.server_port,timeout=5);headers={"Content-Type":"application/json"}| (extra or {})
    if key:headers["Authorization"]="Bearer "+key
    c.request("POST" if data is not None else "GET",path,json.dumps(data) if data is not None else None,headers);r=c.getresponse();status=r.status;body=json.loads(r.read());c.close();return status,body
   try:
    self.assertEqual(req(self.payload)[0],401)
    self.assertEqual(req(self.payload,self.k["key"],{"Origin":"https://outside.example"})[0],403)
    self.assertEqual(req(self.payload,self.k["key"],{"Host":"outside.example"})[0],403)
    self.assertEqual(req(self.payload|{"stream":True},self.k["key"])[0],400)
    self.assertEqual(req(self.payload|{"tools":[]},self.k["key"])[0],400)
    self.assertEqual(req(None,self.k["key"],path="/v1/models")[1]["data"][0]["id"],"codex/agent")
    self.assertEqual(req(self.payload,self.k["key"],{"Idempotency-Key":"abc"})[0],200)
    self.assertEqual(req(self.payload,self.k["key"],{"Idempotency-Key":"abc"})[0],200)
    self.assertEqual(self.calls,["codex"])
   finally:h.shutdown();th.join(5)
if __name__=="__main__":unittest.main()
