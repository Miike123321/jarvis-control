"""Read only fresh owner-Dot work metadata; expired heartbeats are unknown."""
import json,os,stat,time
from pathlib import Path
def read(root,now=None):
 now=time.time() if now is None else now
 try:
  p=Path(root)/"dot-work-status.json";st=p.lstat()
  if p.is_symlink() or not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077 or st.st_size>16000:raise ValueError()
  d=json.loads(p.read_text());stamp=d.get("updated_at");expiry=d.get("expires_at")
  if type(stamp) not in (int,float) or type(expiry) not in (int,float) or not stamp<=now+5 or not now<expiry<=stamp+600:raise ValueError()
  tasks=d.get("active")
  if not isinstance(tasks,list):raise ValueError()
  labels=[str(x.get("label",""))[:150] for x in tasks[:15] if isinstance(x,dict) and x.get("status")=="running" and x.get("label")]
  return {"known":True,"active":len(labels),"tasks":labels,"updated_at":stamp}
 except (OSError,ValueError,TypeError):return {"known":False,"active":0,"tasks":[]}
