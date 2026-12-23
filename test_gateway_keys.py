import tempfile,unittest,threading
from pathlib import Path
from gateway_keys import GatewayKeys
class KeyTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.path=Path(self.temp.name)/"keys.sqlite";self.now=[100.]
  self.g=GatewayKeys(self.path,clock=lambda:self.now[0])
 def tearDown(self):self.temp.cleanup()
 def test_issue_scope_hash_revoke(self):
  k=self.g.issue("local-client",["codex/default"],per_minute=3)
  self.assertTrue(k["key"].startswith("jarvis_"))
  self.assertNotIn(k["key"].encode(),self.path.read_bytes())
  self.assertNotIn(k["key"],str(self.g.list_keys()))
  self.assertTrue(self.g.authorize(k["key"],"codex/default")["ok"])
  self.assertEqual(self.g.authorize(k["key"],"gemini/default")["reason"],"scope_denied")
  self.assertTrue(self.g.revoke(k["id"]))
  self.assertEqual(self.g.authorize(k["key"],"codex/default")["reason"],"invalid_key")
 def test_rate_limit_and_backward_clock(self):
  k=self.g.issue("a",["gemini/*"],per_minute=1)["key"]
  self.assertTrue(self.g.authorize(k,"gemini/test")["ok"])
  self.assertEqual(self.g.authorize(k,"gemini/test")["reason"],"rate_limited")
  self.now[0]=1;self.assertEqual(self.g.authorize(k,"gemini/test")["reason"],"rate_limited")
  self.now[0]=121;self.assertTrue(self.g.authorize(k,"gemini/test")["ok"])
 def test_expiration_and_invalid(self):
  k=self.g.issue("a",["codex/default"],expires_seconds=2)["key"];self.now[0]=102
  self.assertEqual(self.g.authorize(k,"codex/default")["reason"],"invalid_key")
  for scopes in ([],["openai/default"],["codex/../a"],["*/*"]):
   with self.assertRaises(ValueError):self.g.issue("a",scopes)
 def test_concurrent_limit(self):
  k=self.g.issue("test",["codex/default"],per_minute=1)["key"];barrier=threading.Barrier(2);out=[]
  def attempt():
   x=GatewayKeys(self.path,clock=lambda:self.now[0]);barrier.wait(3);out.append(x.authorize(k,"codex/default")["ok"])
  ts=[threading.Thread(target=attempt) for _ in range(2)]
  for t in ts:t.start()
  for t in ts:t.join(5)
  self.assertEqual(sorted(out),[False,True])
 def test_friday_requires_exact_scope(self):
  for scope in ("friday/*","friday/other"):
   with self.assertRaises(ValueError):self.g.issue("test",[scope])
  k=self.g.issue("local",["friday/agent"])["key"]
  self.assertTrue(self.g.authorize(k,"friday/agent")["ok"])
  self.assertEqual(self.g.authorize(k,"codex/agent")["reason"],"scope_denied")
 def test_db_private(self):
  self.path.chmod(0o644)
  with self.assertRaises(PermissionError):GatewayKeys(self.path)
  self.path.chmod(0o600)
if __name__=="__main__":unittest.main()
