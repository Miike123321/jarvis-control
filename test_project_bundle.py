import tempfile,unittest,json
from pathlib import Path
from unittest.mock import patch
import project_bundle
class BundleTests(unittest.TestCase):
 def test_private_project_and_asset_scope(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d);a=p/"15-assets";a.mkdir();f=p/"15.json";f.write_text(json.dumps({"project_id":"15","sections":{"presentations":[{"slides":[{"asset":"slide-01.png"}]}]}}));f.chmod(0o600)
   a1=a/"slide-01.png";a1.write_bytes(b"\x89PNG\r\n\x1a\nfixture");a1.chmod(0o600)
   with patch.object(project_bundle,"BASE",p):
    self.assertEqual(project_bundle.load("15")["project_id"],"15");self.assertTrue(project_bundle.asset("15","slide-01.png").startswith(b"\x89PNG"))
    with self.assertRaises(ValueError):project_bundle.load("../15")
    with self.assertRaises(FileNotFoundError):project_bundle.asset("15","unlisted.png")
    with self.assertRaises(ValueError):project_bundle.asset("15","../15.json")
if __name__=="__main__":unittest.main()
