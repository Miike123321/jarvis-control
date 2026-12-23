"""Mandatory independent reviewer for older agents; accepts a bounded exact draft via stdin."""
from pathlib import Path
from contextlib import closing
import hashlib,json,os,re,sqlite3,stat,sys,time
from quality_review import Gate,pack
from quality_gate import local_claim_checks
from project_workspace import safe_url
ID=re.compile(r"^[A-Za-z0-9_.:-]{1,120}$")
def review(payload,*,gate=None):
 if not isinstance(payload,dict) or set(payload)!={"id","author","instructions","context","candidate","claims"}:raise ValueError("Expected exact draft envelope")
 id=payload["id"];author=payload["author"];prompt=payload["instructions"];candidate=payload["candidate"];context=payload["context"];claims=payload["claims"]
 if not isinstance(id,str) or not ID.fullmatch(id) or author not in ("codex","gemini"):raise ValueError("Invalid actor or request")
 if not all(isinstance(x,str) and x.strip() for x in (prompt,context,candidate)) or len(prompt)+len(context)+len(candidate)>10000 or not isinstance(claims,list) or len(claims)>20:raise ValueError("Use bounded relevant source context")
 issues=local_claim_checks(claims)
 if issues:return {"approved":False,"audit":{"status":"local_blocked","issues":issues}}
 known=set(re.findall(r"https://[^\s<>\"']+",context+" "+prompt))
 if any(not safe_url(c.get("source_url")) or c.get("source_url") not in known for c in claims if c.get("status") in ("fact","approved_requirement")):raise ValueError("Claim source must be included in the context")
 def validate(value):
  if not isinstance(value,str) or not value.strip() or len(value)>6000:raise ValueError("Invalid draft")
  urls={u.rstrip(".,;)") for u in re.findall(r"https://[^\s<>\"']+",value)}
  if not urls.issubset({u.rstrip(".,;)") for u in known}):raise ValueError("Draft includes an unverified link")
  paragraphs=[" ".join(x.casefold().split()) for x in value.split("\n") if len(x.strip())>40]
  if len(set(paragraphs))!=len(paragraphs):raise ValueError("Repeated paragraph")
  return value
 result=(gate or Gate()).run(author=author,candidate=candidate,author_prompt=prompt+"\nПроверенные материалы: "+context,context={"task":prompt,"sources":context,"claims":claims},validate=validate)
 return {"approved":result.approved,"candidate":result.candidate if result.approved else None,"audit":result.audit,"requires_owner_approval":True}
def execute(root,payload,*,gate=None):
 root=Path(root);p=root/"legacy-review.sqlite"
 try:fd=os.open(p,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600);os.close(fd)
 except FileExistsError:pass
 st=p.lstat()
 if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077:raise PermissionError("Private review database required")
 digest=hashlib.sha256(pack(payload).encode()).hexdigest();id=payload.get("id")
 if not isinstance(id,str) or not ID.fullmatch(id):raise ValueError("Invalid request ID")
 with closing(sqlite3.connect(p,isolation_level=None,timeout=10)) as c:
  c.execute("CREATE TABLE IF NOT EXISTS reviews(id TEXT PRIMARY KEY,digest TEXT,state TEXT,result TEXT,created REAL,updated REAL)")
  c.execute("BEGIN IMMEDIATE")
  try:
   r=c.execute("SELECT digest,state,result FROM reviews WHERE id=?",(id,)).fetchone()
   if r:
    c.execute("COMMIT")
    if r[0]!=digest:raise ValueError("Request ID reused with different content")
    if r[1]=="done":return json.loads(r[2])
    return {"approved":False,"audit":{"status":"uncertain","reason":"Предыдущий запуск не подтверждён; не повторяем автоматически"}}
   c.execute("INSERT INTO reviews VALUES(?,?,'running',NULL,?,?)",(id,digest,time.time(),time.time()));c.execute("COMMIT")
  except Exception:
   if c.in_transaction:c.execute("ROLLBACK")
   raise
 try:result=review(payload,gate=gate)
 except (ValueError,TypeError,KeyError) as e:result={"approved":False,"audit":{"status":"blocked","reason":str(e)[:300]}}
 with closing(sqlite3.connect(p,isolation_level=None)) as c:c.execute("UPDATE reviews SET state='done',result=?,updated=? WHERE id=? AND digest=?",(pack(result),time.time(),id,digest))
 return result
if __name__=="__main__":
 root=Path(__file__).resolve().parent.parent/".jarvis-control"
 try:
  payload=json.loads(sys.stdin.read(30000));r=execute(root,payload);print(json.dumps(r,ensure_ascii=False))
 except (ValueError,TypeError,OSError) as e:print(json.dumps({"approved":False,"audit":{"status":"blocked","reason":str(e)[:300]}},ensure_ascii=False))
