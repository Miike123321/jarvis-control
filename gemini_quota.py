"""Antigravity CLI Gemini subscription limits, distinct from Gemini Apps."""
from datetime import datetime
import json,math
RESERVE=.30
def parse_usage(raw):
    try: groups=json.loads(raw)["command"]["data"]["groups"] if isinstance(raw,str) else raw["command"]["data"]["groups"]
    except (TypeError,KeyError,ValueError):return None
    candidates=[]
    for g in groups:
        if not isinstance(g,dict) or "gemini" not in str(g.get("name","")).casefold():continue
        for b in g.get("buckets",[]):
            try:
                if not isinstance(b,dict) or isinstance(b.get("remaining_fraction"),bool):continue
                r=float(b["remaining_fraction"])
                if not math.isfinite(r) or not 0<=r<=1:continue
            except (TypeError,KeyError,ValueError):continue
            reset=None
            try:
                dt=datetime.fromisoformat(str(b["reset_time"]).replace("Z","+00:00"))
                if dt.tzinfo:reset=dt.isoformat()
            except (KeyError,ValueError):pass
            win=str(b.get("window","unknown")).strip().lower()
            if win not in ("weekly","daily","5h","five_hour","five-hour","hourly"):win="unknown"
            candidates.append({"fraction":r,"remaining_pct":round(100*r,1),"authorized":True,"ready":r>=RESERVE,"reserve_pct":RESERVE*100,"source":"Antigravity CLI","group":"Gemini Models","window":win,"reset_at":reset})
    return min(candidates,key=lambda x:x["fraction"]) if candidates else None
