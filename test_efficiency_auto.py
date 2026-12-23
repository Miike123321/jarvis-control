import json
import os
from pathlib import Path
import sqlite3
import tempfile
import time
import unittest
from contextlib import closing
from efficiency_auto import advise, task_advice, readonly, LIMIT


class EfficiencyAutoTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.now = time.time()

    def tearDown(self):
        self.tmp.cleanup()

    def db(self, name, schema, data=()):
        p = self.root / name
        p.touch(mode=0o600)
        with closing(sqlite3.connect(p)) as c:
            c.executescript(schema)
            for sql, rows in data:
                c.executemany(sql, rows)
            c.commit()
        return p

    def test_empty_no_creation_no_fabrication(self):
        result = advise(self.root, [], self.now)
        self.assertEqual(list(self.root.iterdir()), [])
        self.assertEqual(result["models"], {})
        self.assertIsNone(result["subscription_cost_per_call"])
        self.assertEqual(result["values"]["observations"], 0)
        self.assertFalse(result["values"]["comparable_medians"])

    def test_quality_gate_not_task_success_and_private_inputs_never_emitted(self):
        quality = json.dumps({"status": "unavailable", "attempts": 2, "issues": [{"reason": "secret body"}]})
        self.db("pm-decisions.sqlite", "CREATE TABLE project_chat(id, body, answer, quality);",
                [("INSERT INTO project_chat VALUES(?,?,?,?)", [("case", "private prompt", "secret answer", quality)])])
        items = [{"id": "task", "reference": "case", "kind": "chat", "status":"succeeded", "attempts":1, "updated":self.now},
                 {"id":"off","kind":"offline","status":"done","attempts":None,"updated":self.now},
                 {"id":"busy","kind":"chat","status":"running","updated":self.now}]
        result = advise(self.root, items, self.now)
        self.assertEqual(result["gate_counts"], {"unavailable":1, "offline_unreviewed":1})
        self.assertIn("не пройден", items[0]["efficiency"]["quality"])
        self.assertIn("платный API", items[0]["efficiency"]["action"])
        self.assertNotIn("efficiency", items[2])
        payload = json.dumps({"items":items,"report":result}, ensure_ascii=False)
        for data in ("secret body", "private prompt", "secret answer"):
            self.assertNotIn(data, payload)

    def test_review_matches_exact_revision(self):
        self.db("intake.sqlite", "CREATE TABLE tasks(id,payload); CREATE TABLE intake_results(run_id,revision,step_id,result);",
                [("INSERT INTO tasks VALUES(?,?)", [("t",json.dumps({"run":"run","revision":"r1","ignored":"hidden"}))]),
                 ("INSERT INTO intake_results VALUES(?,?,?,?)", [
                     ("run","r1","review",json.dumps({"quality":{"status":"blocked","attempts":2}})),
                     ("run","r2","review",json.dumps({"quality":{"status":"passed","attempts":1}}))])])
        data=[{"id":"t","kind":"intake","reference":"run","step":"review","status":"succeeded","updated":self.now,"attempts":1}]
        report=advise(self.root,data,self.now)
        self.assertEqual(report["gate_counts"],{"blocked":1})

    def test_measured_tokens_sample_bounded_no_double_count(self):
        self.db("model-execution.sqlite", "CREATE TABLE jobs(provider,state,started,usage);",
                [("INSERT INTO jobs VALUES(?,?,?,?)", [
                    ("codex","done",self.now,'{"input_tokens":10,"output_tokens":20}'),
                    ("gemini","done",self.now,'{"total_tokens":50}'),
                    ("gemini","blocked",self.now,'{}'),
                    ("other","done",self.now,'{"total_tokens":90}')])])
        self.db("route-events.sqlite","CREATE TABLE events(route,created);",
                [("INSERT INTO events VALUES(?,?)",[("qwen",self.now)]*(LIMIT+1))])
        report=advise(self.root,[],self.now)
        self.assertEqual(report["models"]["codex"]["reported_tokens"],30)
        self.assertEqual(report["models"]["gemini"]["token_samples"],1)
        self.assertEqual(report["models"]["gemini"]["reported_tokens"],50)
        self.assertNotIn("other",report["models"])
        self.assertTrue(report["route_sample_truncated"])
        self.assertEqual(report["routes"]["qwen"],LIMIT)
        self.assertIsNone(report["subscription_cost_per_call"])

    def test_only_recorded_comparable_baseline(self):
        data=[]
        for method,owner in (("manual",20),("jarvis",12)):
            for _ in range(3):
                data.append(("other",method,20,owner,None,1,1,"2026-12-23"))
        data += [("project_passport","manual",20,20,None,1,1,"2026-12-23")]
        self.db("value.sqlite3","CREATE TABLE outcomes(task,method,elapsed_min,owner_min,cost_usd,accepted,rework_min,recorded);",
                [("INSERT INTO outcomes VALUES(?,?,?,?,?,?,?,?)",data)])
        v=advise(self.root,[],self.now)["values"]
        self.assertEqual(v["observations"],7)
        self.assertEqual(v["comparable_medians"],[{"task":"other","baseline":"manual","sample_sizes":[3,3],"owner_median_difference_min":8,"elapsed_median_difference_min":0}])

    def test_invalid_json_and_insecure_file_are_fail_closed(self):
        p=self.db("model-execution.sqlite","CREATE TABLE jobs(provider,state,started,usage);",
            [("INSERT INTO jobs VALUES(?,?,?,?)",[("codex","done",self.now,"invalid json")])])
        self.assertEqual(advise(self.root,[],self.now)["models"]["codex"]["token_samples"],0)
        p.chmod(0o644)
        report=advise(self.root,[],self.now)
        self.assertIn("models",report["warnings"])
        self.assertEqual(report["models"],{})
        p.unlink()
        p.symlink_to("/dev/null")
        self.assertIn("models",advise(self.root,[],self.now)["warnings"])

    def test_ambiguity_never_suggest_retry_and_gate_states_known(self):
        item={"kind":"cloud","status":"needs_check","attempts":2}
        out=task_advice(item)
        self.assertIn("не повторять",out["action"])
        self.assertIsNone(task_advice({"status":"queued"}))
        self.assertIn("приёмка отдельно",task_advice({"status":"done"},"passed",1)["quality"])

if __name__=="__main__":
    unittest.main()
