import os, tempfile, unittest, threading, sqlite3
from durable_tasks import DurableTasks

class DurableTasksTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.path=os.path.join(self.tmp.name,'tasks.db'); self.now=[100.0]
        self.a=DurableTasks(self.path,clock=lambda:self.now[0],max_attempts=2)
    def tearDown(self): self.a.close(); self.tmp.cleanup()
    def test_idempotent_submit(self):
        x=self.a.submit('k',{'z':1,'a':2}); self.assertEqual(x,self.a.submit('k',{'a':2,'z':1}));
        with self.assertRaises(ValueError): self.a.submit('k',{'ignored':True})
        self.assertEqual(self.a.get(x)['payload'],{'z':1,'a':2})
    def test_dependency_gating(self):
        p=self.a.submit('p',1); c=self.a.submit('c',2,[p]); t=self.a.claim('w'); self.assertEqual(t['id'],p); self.assertIsNone(self.a.claim('second')); self.a.finish(p,t['claim_token']); self.assertEqual(self.a.claim('w')['id'],c)
        with self.assertRaises(ValueError): self.a.submit('bad',0,['missing'])
    def test_two_connections_and_fencing(self):
        b=DurableTasks(self.path,clock=lambda:self.now[0]); tid=self.a.submit('x',0,retry_safe=True); t=self.a.claim('a',2); self.assertIsNone(b.claim('b'))
        self.now[0]+=5; old=t['claim_token']; t2=b.claim('b',2); self.assertEqual(t2['id'],tid)
        with self.assertRaises(ValueError): self.a.finish(tid,old)
        b.finish(tid,t2['claim_token']); b.close()
    def test_expired_retry_bounded(self):
        tid=self.a.submit('x',0,retry_safe=True); first=self.a.claim('a',1); self.now[0]+=2; second=self.a.claim('b',1); self.assertEqual(second['attempts'],2)
        self.now[0]+=2; self.assertIsNone(self.a.claim('c')); self.assertEqual(self.a.get(tid)['state'],'failed')
    def test_errors_and_cancel(self):
        tid=self.a.submit('x',0); t=self.a.claim('w'); self.a.finish(tid,t['claim_token'],error='E'*2000); self.assertNotIn('E'*20,self.a.get(tid)['error'])
        other=self.a.submit('y',0); self.assertTrue(self.a.cancel(other)); self.assertEqual(self.a.get(other)['state'],'cancelled')
        with self.assertRaises(ValueError): self.a.finish(tid,t['claim_token'])

    def test_ambiguous_expiry_blocks_without_retry(self):
        tid=self.a.submit('ambiguous',0); task=self.a.claim('worker',2)
        self.now[0]+=3; self.assertIsNone(self.a.claim('other')); self.assertEqual(self.a.get(tid)['state'],'blocked')
        with self.assertRaises(ValueError): self.a.finish(tid,task['claim_token'])
    def test_checkpoint_and_heartbeat(self):
        tid=self.a.submit('y',0,retry_safe=True); task=self.a.claim('w',2)
        self.a.checkpoint(tid,task['claim_token'],{'step':2}); self.a.heartbeat(tid,task['claim_token'],10)
        self.now[0]+=3; self.assertIsNone(self.a.claim('other')); self.assertEqual(self.a.get(tid)['checkpoint'],{'step':2})
        self.a.finish(tid,task['claim_token']); self.assertFalse(self.a.cancel(tid))

    def test_concurrent_claims(self):
        tid=self.a.submit('concurrent',0,retry_safe=True)
        barrier=threading.Barrier(2); results=[]; errors=[]
        def worker(name):
            try:
                c=DurableTasks(self.path,clock=lambda:self.now[0])
                barrier.wait(timeout=3); results.append(c.claim(name,2)); c.close()
            except BaseException as e: errors.append(e)
        workers=[threading.Thread(target=worker,args=(x,)) for x in ('a','b')]
        for th in workers: th.start()
        for th in workers: th.join(5)
        self.assertFalse(errors)
        self.assertEqual(len(results),2)
        self.assertEqual([x['id'] for x in results if x is not None],[tid])

    def test_nonfinite_leases_rejected(self):
        tid=self.a.submit('finite',0,retry_safe=True)
        for val in (float('nan'),float('inf'),-1,0,True,'2'):
            with self.assertRaises(ValueError): self.a.claim('w',val)
        task=self.a.claim('w',2)
        for val in (float('nan'),float('inf')):
            with self.assertRaises(ValueError): self.a.heartbeat(tid,task['claim_token'],val)
        self.a.finish(tid,task['claim_token'])
    def test_concurrent_legacy_migration(self):
        path=os.path.join(self.tmp.name,'legacy.db')
        db=sqlite3.connect(path)
        db.execute("CREATE TABLE tasks(id TEXT PRIMARY KEY, idempotency_key TEXT NOT NULL UNIQUE, payload TEXT NOT NULL, state TEXT NOT NULL, dependencies TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, owner TEXT, lease_until REAL, claim_token TEXT, checkpoint TEXT, error TEXT, created REAL NOT NULL, updated REAL NOT NULL)")
        db.commit(); db.close()
        barrier=threading.Barrier(2); errors=[]
        def worker():
            try:
                barrier.wait(timeout=3)
                c=DurableTasks(path);c.close()
            except Exception as e:errors.append(e)
        workers=[threading.Thread(target=worker) for _ in range(2)]
        for t in workers:t.start()
        for t in workers:t.join(5)
        self.assertFalse(errors)
        db=sqlite3.connect(path); columns={x[1] for x in db.execute('PRAGMA table_info(tasks)')};db.close()
        self.assertTrue({'retry_safe','max_attempts'}<=columns)

if __name__=='__main__': unittest.main()
