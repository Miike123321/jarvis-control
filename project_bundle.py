"""Read-only private per-project source snapshot and preview assets. Never in Git."""
from pathlib import Path
import json,os,re,stat
BASE=Path.home()/".jarvis-project-workspace"
ID=re.compile(r"^[A-Za-z0-9_-]{1,80}$")
FILE=re.compile(r"^[A-Za-z0-9_-]{1,80}\.png$")
def private_path(p):
    if p.is_symlink():raise ValueError("Unsafe file")
    st=p.lstat()
    if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077:raise ValueError("Private owned file required")
    return p
def load(project_id):
    if not isinstance(project_id,str) or not ID.fullmatch(project_id):raise ValueError("Invalid project")
    p=private_path(BASE/(project_id+".json"))
    if p.stat().st_size>512000:raise ValueError("Oversized bundle")
    x=json.loads(p.read_text(encoding="utf-8"))
    if x.get("project_id")!=project_id or not isinstance(x.get("sections"),dict):raise ValueError("Invalid bundle")
    return x
def asset(project_id,name):
    if not isinstance(name,str) or not FILE.fullmatch(name):raise ValueError("Invalid asset")
    x=load(project_id)
    names={s.get("asset") for blocks in x["sections"].values() if isinstance(blocks,list) for block in blocks if isinstance(block,dict) for s in block.get("slides",[]) if isinstance(s,dict)}
    if name not in names:raise FileNotFoundError(name)
    directory=BASE/(project_id+"-assets")
    if BASE.is_symlink() or directory.is_symlink():raise ValueError("Unsafe directory")
    p=private_path(directory/name)
    if p.stat().st_size>3000000:raise ValueError("Oversized preview")
    raw=p.read_bytes()
    if not raw.startswith(b"\x89PNG\r\n\x1a\n"):raise ValueError("Invalid PNG")
    return raw
