import tempfile,unittest
from unittest.mock import patch
from pathlib import Path
from system_topology import snapshot
class TopologyTest(unittest.TestCase):
 def setUp(self):
  self.mock=patch("plugin_inventory.snapshot",return_value=[]);self.mock.start();self.addCleanup(self.mock.stop)
 def test_no_false_positive_and_no_private_data(self):
  with tempfile.TemporaryDirectory() as tmp:
   d=snapshot(Path(tmp),ff={"installed":True,"online":False,"secret":"never"},chrome=lambda:{"online":True,"private":"never"},dify=lambda:{"reachable":False},facts_fn=lambda r:{"watch":True,"allowed":104,"local_model":True,"drive":"connected","gateway":True},qwen_fn=lambda:{"worker_ready":False,"network_denied":False,"raw":"never"},metrics_fn=lambda r:{})
   n={x["id"]:x for x in d["nodes"]};self.assertEqual(n["qwen"]["state"],"partial");self.assertEqual(n["freefall"]["state"],"offline");self.assertEqual(n["drive"]["state"],"online");self.assertEqual(n["watch"]["state"],"online");self.assertNotIn("never",str(d))
 def test_ready_requires_network_isolation(self):
  with tempfile.TemporaryDirectory() as tmp:
   d=snapshot(Path(tmp),facts_fn=lambda r:{},qwen_fn=lambda:{"worker_ready":True,"network_denied":False},metrics_fn=lambda r:{})
   self.assertNotEqual(next(x for x in d["nodes"] if x["id"]=="qwen")["state"],"online")
 def test_desktop_process_not_cloud_connectivity(self):
  with tempfile.TemporaryDirectory() as tmp:
   d=snapshot(Path(tmp),facts_fn=lambda r:{},qwen_fn=lambda:{},metrics_fn=lambda r:{},dc_fn=lambda:("ready","remote process only"))
   n={x["id"]:x for x in d["nodes"]}
   self.assertEqual(n["desktop-commander"]["state"],"ready")
   self.assertEqual(n["dot"]["state"],"unknown")
   self.assertEqual(n["quality"]["state"],"ready")
if __name__=="__main__":unittest.main()
