import unittest,json
from unittest.mock import patch
import gateway_friday as g
class FridayTests(unittest.TestCase):
 def test_health_is_worker_actual(self):
  for state,expected in (({"worker_ready":True,"network_denied":True},True),({"worker_ready":True,"network_denied":False},False),({},False)):
   with patch("gateway_friday.health",return_value=state):self.assertEqual(g.isolation_ready(None),expected)
 def test_request_only_no_implicit_context(self):
  messages=[{"role":"user","content":"8+9"}]
  def infer(mode,payload):
   self.assertEqual(mode,"gateway");self.assertEqual(len(payload),2);self.assertEqual(json.loads(payload[1]["content"].split(": ",1)[1]),messages);return "17"
  with patch("gateway_friday.infer",side_effect=infer):self.assertEqual(g.run_local(None,messages),{"status":"response_ready","response":"17"})
 def test_error_no_fallback(self):
  with patch("gateway_friday.infer",side_effect=RuntimeError("blocked")):self.assertEqual(g.run_local(None,[{"role":"user","content":"ok"}])["status"],"blocked")
 def test_invalid_payload(self):
  with patch("gateway_friday.infer",side_effect=AssertionError("must not call")):self.assertEqual(g.run_local(None,[{"role":"user","content":"x"*6001}])["status"],"blocked")
if __name__=="__main__":unittest.main()
