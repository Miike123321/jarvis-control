import threading,json,urllib.request,http.client,unittest
from http.server import ThreadingHTTPServer
from unittest.mock import patch
import server
class SetupHttpTests(unittest.TestCase):
 def test_static_and_local_setup(self):
  with ThreadingHTTPServer(("127.0.0.1",0),server.Handler) as httpd:
   t=threading.Thread(target=httpd.serve_forever,daemon=True);t.start()
   base="http://127.0.0.1:"+str(httpd.server_port)
   try:
    for path,expected in [("/setup",b"jarvis-setup-mount"),("/setup/",b"jarvis-setup-mount"),("/setup_wizard.js",b"JarvisSetupWizard"),("/setup_wizard.css",b"jsw-root"),("/setup_wizard_host.js",b"/api/setup/status")]:
     with urllib.request.urlopen(base+path,timeout=5) as r:
      self.assertEqual(r.status,200);self.assertIn(expected,r.read())
    with urllib.request.urlopen(base+"/",timeout=5) as r:
     main=r.read();self.assertNotIn(b"jarvis-setup-mount",main);self.assertNotIn(b'href="#setup"',main);self.assertNotIn(b"setup_wizard_host.js",main);self.assertNotIn(b"setup_wizard.css",main)
    with patch("server.setup_status.snapshot", return_value={"backendAvailable":True,"backendHealth":{"status":"ok","checkedAt":"2026-12-22T21:08:00Z"},"steps":{"launch":{"status":"unknown"}}}):
     with urllib.request.urlopen(base+"/api/setup/status",timeout=5) as r:
      self.assertEqual(json.load(r)["steps"]["launch"]["status"],"unknown")
    c=http.client.HTTPConnection("127.0.0.1",httpd.server_port,timeout=5);c.request("GET","/api/setup/status",headers={"Host":"invalid.example"});response=c.getresponse();self.assertEqual(response.status,403);response.read();c.close()
   finally:httpd.shutdown();t.join(5)
if __name__=="__main__":unittest.main()
