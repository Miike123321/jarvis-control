"""Local client-key registry for the planned JARVIS Gateway; no model calls."""
from __future__ import annotations
import hashlib, json, math, os, re, secrets, sqlite3, stat, time, uuid
from pathlib import Path
from contextlib import closing
PROVIDERS=frozenset({"codex","gemini","claude","ollama","friday"})
ROUTE=re.compile(r"^[a-z][a-z0-9_-]{0,30}/(?:[a-zA-Z0-9_.:-]{1,100}|\*)$")

class GatewayKeys:
    def __init__(self,path,*,clock=time.time):
        self.path=Path(path)
        self.clock=clock
        self.path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
        # Never replace a pre-existing file or follow a symlink.
        try:
            fd=os.open(self.path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
            os.close(fd)
        except FileExistsError: pass
        st=self.path.lstat()
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode & 0o077:
            raise PermissionError("gateway key database must be a private owned regular file")
        with closing(self._connect()) as db:
            db.execute("CREATE TABLE IF NOT EXISTS client_keys(id TEXT PRIMARY KEY,name TEXT NOT NULL, digest TEXT UNIQUE NOT NULL, scopes TEXT NOT NULL, cap INTEGER NOT NULL, expires REAL, revoked INTEGER NOT NULL DEFAULT 0, created REAL NOT NULL, bucket INTEGER, used INTEGER NOT NULL DEFAULT 0)")
    def _connect(self):
        db=sqlite3.connect(self.path,timeout=10,isolation_level=None)
        db.row_factory=sqlite3.Row
        db.execute("PRAGMA busy_timeout=10000")
        return db
    @staticmethod
    def _digest(token):return hashlib.sha256(token.encode("ascii")).hexdigest()
    @staticmethod
    def _scope(value,*,wildcards=False):
        if not isinstance(value,str) or not ROUTE.fullmatch(value) or value.split("/")[0] not in PROVIDERS or ("*" in value and not wildcards):
            raise ValueError("invalid provider/model route")
        if value.startswith("friday/") and value!="friday/agent":raise ValueError("Friday requires explicit friday/agent scope")
        return value
    def issue(self,name,scopes,*,per_minute=30,expires_seconds=None):
        if not isinstance(name,str) or not 1<=len(name.strip())<=80:
            raise ValueError("invalid client name")
        if not isinstance(per_minute,int) or isinstance(per_minute,bool) or not 1<=per_minute<=600:
            raise ValueError("invalid limit")
        routes=sorted({self._scope(x,wildcards=True) for x in scopes})
        if not routes:raise ValueError("scope required")
        if expires_seconds is not None and (isinstance(expires_seconds,bool) or not isinstance(expires_seconds,(int,float)) or not math.isfinite(expires_seconds) or expires_seconds<=0):
            raise ValueError("invalid expiry")
        now=self.clock(); token="jarvis_"+secrets.token_urlsafe(32);id=str(uuid.uuid4())
        with closing(self._connect()) as db:
            db.execute("INSERT INTO client_keys(id,name,digest,scopes,cap,expires,created) VALUES(?,?,?,?,?,?,?)",(id,name.strip(),self._digest(token),json.dumps(routes),per_minute,None if expires_seconds is None else now+expires_seconds,now))
        return {"id":id,"key":token} # Show once; caller must never log the key.
    def revoke(self,key_id):
        with closing(self._connect()) as db:
            return db.execute("UPDATE client_keys SET revoked=1 WHERE id=? AND revoked=0",(key_id,)).rowcount==1
    def list_keys(self):
        with closing(self._connect()) as db:
            rows=db.execute("SELECT id,name,scopes,cap,expires,revoked,created FROM client_keys ORDER BY created,id").fetchall()
            return [dict(r,scopes=json.loads(r["scopes"]),revoked=bool(r["revoked"])) for r in rows]
    def inspect(self,token,route=None):
        try:
            if not isinstance(token,str) or not re.fullmatch(r"jarvis_[A-Za-z0-9_-]{43}",token):return {"ok":False,"reason":"invalid_key"}
            if route is not None:route=self._scope(route)
            digest=self._digest(token)
        except (ValueError,UnicodeError):return {"ok":False,"reason":"invalid_route"}
        with closing(self._connect()) as db:
            row=db.execute("SELECT * FROM client_keys WHERE digest=?",(digest,)).fetchone()
            if not row or row["revoked"] or (row["expires"] is not None and self.clock()>=row["expires"]):return {"ok":False,"reason":"invalid_key"}
            scopes=json.loads(row["scopes"])
            if route is not None and route not in scopes and route.split("/")[0]+"/*" not in scopes:return {"ok":False,"reason":"scope_denied"}
            return {"ok":True,"key_id":row["id"],"scopes":scopes}
    def authorize(self,token,route):
        """Atomically authorize one request; accepts exact routes or provider/*."""
        try:
            route=self._scope(route)
            if not isinstance(token,str) or not re.fullmatch(r"jarvis_[A-Za-z0-9_-]{43}",token):
                return {"ok":False,"reason":"invalid_key"}
            digest=self._digest(token)
        except (ValueError,UnicodeError):
            return {"ok":False,"reason":"invalid_route"}
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                row=db.execute("SELECT * FROM client_keys WHERE digest=?",(digest,)).fetchone();now=self.clock()
                if not row or row["revoked"] or (row["expires"] is not None and now>=row["expires"]):
                    result={"ok":False,"reason":"invalid_key"}
                elif route not in json.loads(row["scopes"]) and route.split("/")[0]+"/*" not in json.loads(row["scopes"]):
                    result={"ok":False,"reason":"scope_denied"}
                else:
                    bucket=int(now//60)
                    if row["bucket"] is not None:bucket=max(bucket,row["bucket"]) # wall clock moving backward cannot reset quota.
                    used=row["used"] if row["bucket"]==bucket else 0
                    if used>=row["cap"]:result={"ok":False,"reason":"rate_limited"}
                    else:
                        db.execute("UPDATE client_keys SET bucket=?,used=? WHERE id=?",(bucket,used+1,row["id"]))
                        result={"ok":True,"key_id":row["id"],"remaining":row["cap"]-used-1}
                db.execute("COMMIT");return result
            except Exception:
                db.execute("ROLLBACK");raise
