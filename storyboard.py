"""Local versioned presentation storyboard; no inference, Slides writes or publishing."""
from __future__ import annotations
import json,sqlite3,time,uuid
from contextlib import closing
from project_workspace import safe_url
def field(v,limit,required=False):
    if not isinstance(v,str) or len(v)>limit or (required and not v.strip()):raise ValueError("invalid storyboard text")
    return v.strip()
def normalize_slide(raw,ident=None):
    if not isinstance(raw,dict) or set(raw)-{"title","content","visual","sources"}:raise ValueError("invalid slide fields")
    refs=raw.get("sources",[])
    if not isinstance(refs,list) or len(refs)>20 or any(not safe_url(x) for x in refs):raise ValueError("invalid source links")
    return {"id":ident or str(uuid.uuid4()),"title":field(raw.get("title",""),200,True),"content":field(raw.get("content",""),6000),"visual":field(raw.get("visual",""),4000),"sources":list(dict.fromkeys(refs))}
class Storyboards:
    def __init__(self,path):
        self.path=path
        with closing(self.db()) as c:
            c.execute("CREATE TABLE IF NOT EXISTS storyboard_drafts(id TEXT PRIMARY KEY,project_id TEXT NOT NULL,revision INTEGER NOT NULL,approved_revision INTEGER,data TEXT NOT NULL)")
            c.execute("CREATE TABLE IF NOT EXISTS storyboard_versions(id TEXT NOT NULL,revision INTEGER NOT NULL,data TEXT NOT NULL,at REAL NOT NULL,PRIMARY KEY(id,revision))")
    def db(self):
        c=sqlite3.connect(self.path,isolation_level=None,timeout=10);c.row_factory=sqlite3.Row;return c
    @staticmethod
    def pack(v):return json.dumps(v,ensure_ascii=False,sort_keys=True,separators=(",",":"))
    def get(self,ident):
        with closing(self.db()) as c:
            row=c.execute("SELECT * FROM storyboard_drafts WHERE id=?",(ident,)).fetchone()
        if row is None:raise KeyError(ident)
        return {"id":row["id"],"project_id":row["project_id"],"revision":row["revision"],"approved_revision":row["approved_revision"],**json.loads(row["data"])}
    def create(self,project_id,title,slides,*,audience="",language="ru"):
        project_id=field(project_id,80,True)
        if not isinstance(slides,list) or not 1<=len(slides)<=50:raise ValueError("one to fifty slides required")
        v={"title":field(title,200,True),"audience":field(audience,200),"language":field(language,10,True),"slides":[normalize_slide(x) for x in slides]}
        ident=str(uuid.uuid4());data=self.pack(v)
        with closing(self.db()) as c:
            c.execute("BEGIN IMMEDIATE")
            try:
                c.execute("INSERT INTO storyboard_drafts(id,project_id,revision,data) VALUES(?,?,1,?)",(ident,project_id,data))
                c.execute("INSERT INTO storyboard_versions VALUES(?,1,?,?)",(ident,data,time.time()));c.execute("COMMIT")
            except Exception:c.execute("ROLLBACK");raise
        return self.get(ident)
    def edit_slide(self,ident,slide_id,expected_revision,patch):
        if not isinstance(patch,dict) or not patch or set(patch)-{"title","content","visual","sources"}:raise ValueError("invalid slide patch")
        with closing(self.db()) as c:
            c.execute("BEGIN IMMEDIATE")
            try:
                r=c.execute("SELECT * FROM storyboard_drafts WHERE id=?",(ident,)).fetchone()
                if not r:raise KeyError(ident)
                if r["revision"]!=expected_revision:raise ValueError("revision conflict")
                v=json.loads(r["data"]);found=False
                for index,sl in enumerate(v["slides"]):
                    if sl["id"]==slide_id:
                        data={k:x for k,x in sl.items() if k!="id"};data.update(patch)
                        v["slides"][index]=normalize_slide(data,slide_id);found=True;break
                if not found:raise KeyError(slide_id)
                raw=self.pack(v);revision=expected_revision+1
                c.execute("UPDATE storyboard_drafts SET revision=?,approved_revision=NULL,data=? WHERE id=?",(revision,raw,ident))
                c.execute("INSERT INTO storyboard_versions VALUES(?,?,?,?)",(ident,revision,raw,time.time()));c.execute("COMMIT")
            except Exception:c.execute("ROLLBACK");raise
        return self.get(ident)
    def list(self,project_id):
        project_id=field(project_id,80,True)
        with closing(self.db()) as c:
            rows=c.execute("SELECT id,revision,approved_revision,data FROM storyboard_drafts WHERE project_id=? ORDER BY rowid DESC",(project_id,)).fetchall()
        return [{"id":r["id"],"revision":r["revision"],"approved_revision":r["approved_revision"],"title":json.loads(r["data"])["title"],"slide_count":len(json.loads(r["data"])["slides"])} for r in rows]
    def append_slide(self,ident,expected_revision,slide):
        value=normalize_slide(slide)
        with closing(self.db()) as c:
            c.execute("BEGIN IMMEDIATE")
            try:
                r=c.execute("SELECT * FROM storyboard_drafts WHERE id=?",(ident,)).fetchone()
                if not r:raise KeyError(ident)
                if r["revision"]!=expected_revision:raise ValueError("revision conflict")
                v=json.loads(r["data"])
                if len(v["slides"])>=50:raise ValueError("maximum slide count")
                v["slides"].append(value);raw=self.pack(v);revision=expected_revision+1
                c.execute("UPDATE storyboard_drafts SET revision=?,approved_revision=NULL,data=? WHERE id=?",(revision,raw,ident))
                c.execute("INSERT INTO storyboard_versions VALUES(?,?,?,?)",(ident,revision,raw,time.time()));c.execute("COMMIT")
            except Exception:c.execute("ROLLBACK");raise
        return self.get(ident)
    def approve(self,ident,expected_revision):
        """Call only after an explicit owner approval in the authorized UI."""
        with closing(self.db()) as c:
            n=c.execute("UPDATE storyboard_drafts SET approved_revision=revision WHERE id=? AND revision=?",(ident,expected_revision)).rowcount
            if n!=1:raise ValueError("revision conflict or missing draft")
        return self.get(ident)
    def generation_plan(self,ident,expected_revision,selected):
        draft=self.get(ident)
        if draft["revision"]!=expected_revision or draft["approved_revision"]!=expected_revision:raise ValueError("approved current revision required")
        if not isinstance(selected,list) or not selected or len(set(selected))!=len(selected):raise ValueError("invalid selection")
        matches=[s for s in draft["slides"] if s["id"] in selected]
        if len(matches)!=len(selected):raise ValueError("unknown slide")
        return {k:draft[k] for k in ("id","project_id","revision","title","audience","language")}|{"slides":matches,"mode":"selected_slides_only","status":"approved_plan_not_generated"}
    def history(self,ident):
        with closing(self.db()) as c:
            rows=c.execute("SELECT revision,at FROM storyboard_versions WHERE id=? ORDER BY revision",(ident,)).fetchall()
        return [dict(x) for x in rows]
