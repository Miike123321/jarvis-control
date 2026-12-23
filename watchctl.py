"""Read-only status and fenced alert delivery for the owner's Dot."""
from pathlib import Path
import argparse,json
from watch_runtime import WatchStore
p=argparse.ArgumentParser();p.add_argument("op",choices=("status","claim","ack","pause","resume"));p.add_argument("--db",required=True);p.add_argument("--id");p.add_argument("--token");p.add_argument("--state",choices=("sent","rejected","uncertain"));p.add_argument("--limit",type=int,default=3);a=p.parse_args();s=WatchStore(Path(a.db))
if a.op=="status":out=s.status()
elif a.op=="claim":out={"alerts":s.claim(a.limit)}
elif a.op=="ack":s.ack(a.id,a.token,a.state);out={"ok":True}
else:s.set_meta("enabled","0" if a.op=="pause" else "1");out=s.status()
print(json.dumps(out,ensure_ascii=False))
