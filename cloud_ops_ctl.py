"""Dot-owned dequeue/ack CLI. Do not echo secrets or arbitrary instructions."""
import argparse,json,sys
from cloud_project_ops import CloudOps
p=argparse.ArgumentParser();p.add_argument("op",choices=("status","claim","ack","artifact_prepare","artifact_finish","intake_prepare","checkpoint","change_prepare"));p.add_argument("--db",required=True);p.add_argument("--id");p.add_argument("--token");p.add_argument("--state");p.add_argument("--remote-id");p.add_argument("--remote-url");a=p.parse_args();s=CloudOps(a.db)
if a.op=="status":o=s.status()
elif a.op=="claim":o=s.claim()
elif a.op=="artifact_prepare":
 from pathlib import Path
 from dot_artifact import prepare
 o=prepare(Path(a.db).parent,a.id,a.token)
elif a.op=="artifact_finish":
 from pathlib import Path
 from dot_artifact import finish
 o=finish(Path(a.db).parent,a.id,a.token,a.state,sys.stdin.read(4001),a.remote_id,a.remote_url)
elif a.op=="intake_prepare":
 from pathlib import Path
 from intake_publish import prepare
 o=prepare(Path(a.db).parent,a.id,a.token)
elif a.op=="change_prepare":
 from pathlib import Path
 from project_change import prepare
 o=prepare(Path(a.db).parent,a.id,a.token)
elif a.op=="checkpoint":s.checkpoint(a.id,a.token,json.loads(sys.stdin.read(10001)));o={"ok":True}
else:s.ack(a.id,a.token,a.state,sys.stdin.read(4001));o={"ok":True}
print(json.dumps(o,ensure_ascii=False))
