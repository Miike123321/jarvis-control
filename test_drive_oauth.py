import tempfile,unittest,time,os,json
from pathlib import Path
from unittest.mock import patch
import drive_oauth as d
CONFIG={"installed":{"client_id":"demo-123.apps.googleusercontent.com","client_secret":"synthetic","auth_uri":"https://accounts.google.com/o/oauth2/auth","token_uri":"https://oauth2.googleapis.com/token","redirect_uris":["http://localhost"]}}
class DriveOAuthTests(unittest.TestCase):
 def test_invalid_client_and_endpoint(self):
  with self.assertRaises(ValueError):d.validate_client({"web":{}})
  with self.assertRaises(ValueError):d.validate_client({"installed":CONFIG["installed"]|{"token_uri":"https://not-google.invalid/token"}})
  self.assertEqual(d.validate_client(CONFIG)["installed"]["client_id"],CONFIG["installed"]["client_id"])
 def test_missing_dedicated_cannot_use_ambient_credentials(self):
  from artifact_export import DriveAdapter,DriveAuthError
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);p=root/"missing.json"
   with patch("google.auth.default",side_effect=AssertionError("must not use ambient")) as ambient:
    with self.assertRaises(DriveAuthError):DriveAdapter(credentials_path=p).connect()
    ambient.assert_not_called()
 def test_dangling_symlink_is_blocked(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);directory=root/"drive-auth";directory.mkdir(mode=0o700);p=d.credentials_path(root);p.symlink_to(root/"missing")
   self.assertEqual(d.status(root)["status"],"blocked")
   with self.assertRaises(ValueError):d.start(root,CONFIG)
 def test_explicit_connect_private_and_no_overwrite(self):
  import subprocess
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp)
   self.assertEqual(d.status(root)["status"],"not_connected")
   def login(args,**kwargs):
    path=Path(args[-2]);self.assertIn("--authorize",args);self.assertNotIn("synthetic"," ".join(args));self.assertEqual(path.stat().st_mode&0o777,0o700);self.assertEqual(Path(args[-1]).stat().st_mode&0o777,0o600);self.assertEqual(d.SCOPE,"https://www.googleapis.com/auth/drive.file")
    file=path/"application_default_credentials.json";file.write_text("{}");file.chmod(0o600);return subprocess.CompletedProcess(args,0)
   with patch("drive_oauth.subprocess.run",side_effect=login),patch("drive_oauth.check",return_value={"status":"connected","message":"Synthetic check"}):
    d.start(root,CONFIG)
    for _ in range(30):
     if d.status(root)["status"]=="connected":break
     time.sleep(.03)
    self.assertEqual(d.status(root)["status"],"connected")
    self.assertFalse(list((root/"drive-auth").glob("client-*.json")))
    with self.assertRaises(ValueError):d.start(root,CONFIG)
if __name__=="__main__":unittest.main()
