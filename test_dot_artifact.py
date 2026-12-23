import unittest,hashlib
import test_artifact_export
from dot_artifact import queue,prepare,finish
from cloud_project_ops import CloudOps
class DotArtifactTest(unittest.TestCase):
 def setUp(self):
  self.fixture=test_artifact_export.ExportTests();self.fixture.setUp();self.root=self.fixture.root;self.service=self.fixture.s
 def tearDown(self):self.fixture.tearDown()
 def test_explicit_verified_save(self):
  v=self.fixture.make();self.assertEqual(self.fixture.drive.calls,0)
  r=queue(self.root,"project:1",v["id"],service=self.service);self.assertEqual(r["cloud_state"],"dot_queued")
  queue(self.root,"project:1",v["id"],service=self.service)
  q=CloudOps(self.root/"cloud-project-ops.sqlite");self.assertEqual(q.status(),{"queued":1});c=q.claim()
  p=prepare(self.root,c["id"],c["token"],service=self.service);self.assertEqual(p["sha256"],v["sha256"]);self.assertEqual(self.fixture.drive.calls,0)
  url="https://docs.google.com/presentation/d/synthetic_12345/edit"
  finish(self.root,c["id"],c["token"],"done","Verified synthetic", "synthetic_12345",url,service=self.service)
  self.assertEqual(self.service.view("project:1",v["id"])["remote_url"],url);self.assertEqual(q.status(),{"done":1})
 def test_uncertain_or_stale_no_retry(self):
  v=self.fixture.make();queue(self.root,"project:1",v["id"],service=self.service);q=CloudOps(self.root/"cloud-project-ops.sqlite");c=q.claim()
  self.fixture.store.edit_slide(self.fixture.d["id"],self.fixture.d["slides"][0]["id"],1,{"content":"Changed"})
  with self.assertRaises(ValueError):prepare(self.root,c["id"],c["token"],service=self.service)
  finish(self.root,c["id"],c["token"],"blocked","Source revision changed",service=self.service)
  with self.assertRaises(ValueError):queue(self.root,"project:1",v["id"],service=self.service)
  self.assertEqual(q.status(),{"blocked":1})
if __name__=="__main__":unittest.main()
