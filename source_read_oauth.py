"""Explicit first-party read-only sources; never consult ambient ADC or drive.file."""
from pathlib import Path
from urllib.parse import urlsplit
import argparse,contextlib,json,logging,os,re,stat
from drive_oauth import validate_client
from artifact_export import private_directory
SCOPES={"sheets":"https://www.googleapis.com/auth/spreadsheets.readonly","docs":"https://www.googleapis.com/auth/documents.readonly"}
ID=re.compile(r"^[A-Za-z0-9_-]{10,200}$")
MAX_TEXT=512000

def credential_path(root,kind):
    if kind not in SCOPES:raise ValueError("Unknown read scope")
    return Path(root)/"source-read-auth"/kind/"credentials.json"

def _read_private(p):
    p=Path(p)
    for parent in (p.parent,p.parent.parent):
        st=parent.lstat()
        if parent.is_symlink() or not stat.S_ISDIR(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077:raise ValueError("Unsafe OAuth directory")
    fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW)
    try:
        st=os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077 or st.st_size>16000:raise ValueError("Unsafe OAuth file")
        with os.fdopen(fd,"r",closefd=False) as f:return json.load(f)
    finally:os.close(fd)

def status(root,kind):
    p=credential_path(root,kind)
    if not os.path.lexists(p):return "not_connected"
    try:
        info=_read_private(p)
        if set(info.get("scopes") or [])!={SCOPES[kind]} or info.get("type")!="authorized_user" or not info.get("refresh_token"):return "blocked"
        return "configured_unverified"
    except Exception:return "blocked"

def session(root,kind):
    if status(root,kind)!="configured_unverified":raise ValueError("Нужно отдельное согласие Google на чтение "+kind+".")
    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import AuthorizedSession
    info=_read_private(credential_path(root,kind))
    if set(info.get("scopes") or [])!={SCOPES[kind]} or info.get("type")!="authorized_user":raise ValueError("Invalid OAuth grant")
    creds=Credentials.from_authorized_user_info(info,scopes=[SCOPES[kind]])
    if not creds.has_scopes([SCOPES[kind]]):raise ValueError("Не подтверждён scope чтения")
    return AuthorizedSession(creds)

def fetch_register(root,id,sheet_range="'Реестр проектов'!A5:I"):
    if not isinstance(id,str) or not ID.fullmatch(id):raise ValueError("Invalid register")
    with session(root,"sheets") as s:
        r=s.get("https://sheets.googleapis.com/v4/spreadsheets/"+id,params={"ranges":sheet_range,"includeGridData":"true","fields":"sheets(data(rowData(values(formattedValue,hyperlink,userEnteredValue))))"},timeout=25)
        r.raise_for_status()
        return r.json()["sheets"][0]["data"][0]["rowData"]

def passport_id(link):
    if not isinstance(link,str):raise ValueError("No passport link")
    u=urlsplit(link)
    if u.scheme!="https" or u.netloc!="docs.google.com":raise ValueError("Passport must be a Google Docs URL")
    m=re.fullmatch(r"/document/d/([A-Za-z0-9_-]{10,200})(?:/edit|/view)?/?",u.path)
    if not m:raise ValueError("Invalid passport URL")
    return m.group(1)

def fetch_passport(root,portfolio,project_id):
    """Only an exact passport link already present in the local registry, not arbitrary file ids."""
    if not isinstance(project_id,str) or not re.fullmatch(r"[0-9]{1,4}",project_id):raise ValueError("Invalid project")
    matches=[x for x in portfolio.get("projects",[]) if x.get("id")==project_id]
    if len(matches)!=1:raise ValueError("Project not found or ambiguous")
    fileid=passport_id(matches[0].get("passport"))
    with session(root,"docs") as s:
        with s.get("https://docs.googleapis.com/v1/documents/"+fileid,params={"includeTabsContent":"true","fields":"documentId,tabs"},timeout=25,stream=True) as r:
            r.raise_for_status();raw=bytearray()
            for chunk in r.iter_content(16384):
                raw.extend(chunk)
                if len(raw)>2_000_000:raise ValueError("Passport response too large")
    doc=json.loads(raw)
    if doc.get("documentId")!=fileid:raise ValueError("Passport could not be verified")
    out=[];size=0
    def visit(v):
        nonlocal size
        if isinstance(v,list):
            for x in v:visit(x)
        elif isinstance(v,dict):
            if "textRun" in v:
                text=v["textRun"].get("content","")
                if not isinstance(text,str):raise ValueError("Invalid text run")
                size+=len(text.encode("utf-8"))
                if size>MAX_TEXT:raise ValueError("Passport too large")
                out.append(text)
            else:
                for k in ("body","content","elements","paragraph","table","tableRows","tableCells","tableOfContents","tabs","documentTab","childTabs"):
                    if k in v:visit(v[k])
    # Google Docs uses either legacy body or tab content; don't duplicate if both are present.
    visit(doc.get("tabs") or doc.get("body") or {})
    if not out:raise ValueError("No readable passport text")

    return {"project_id":project_id,"source":matches[0]["passport"],"text":"".join(out)}

def authorize(root,kind,client):
    """Interactive local browser only; no reuse or replacement of export authorizations."""
    from google_auth_oauthlib.flow import InstalledAppFlow
    config=validate_client(json.loads(Path(client).read_text()))
    p=credential_path(root,kind)
    private_directory(p.parent.parent);private_directory(p.parent)
    if os.path.lexists(p):raise ValueError("Existing source-read authorization will not be overwritten")
    flow=InstalledAppFlow.from_client_config(config,[SCOPES[kind]],autogenerate_code_verifier=True)
    logging.disable(logging.CRITICAL)
    with open(os.devnull,"w") as null,contextlib.redirect_stdout(null),contextlib.redirect_stderr(null):
        creds=flow.run_local_server(host="127.0.0.1",port=0,authorization_prompt_message=None,success_message="JARVIS source read consent received. Close this page.",open_browser=True,timeout_seconds=300,prompt="consent")
    if not creds.refresh_token or not creds.has_scopes([SCOPES[kind]]) or set(creds.granted_scopes or creds.scopes or [])!={SCOPES[kind]}:raise ValueError("Requested scope not confirmed")
    v=json.loads(creds.to_json());v["type"]="authorized_user";v.pop("token",None);v["scopes"]=[SCOPES[kind]]
    fd=os.open(p,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"w") as f:json.dump(v,f)
    print("Согласие получено. Фактическое чтение ещё не проверено.")

def main():
    a=argparse.ArgumentParser(description="Separate local read-only Google OAuth")
    a.add_argument("kind",choices=sorted(SCOPES));a.add_argument("action",choices=["status","connect"])
    a.add_argument("--client");a.add_argument("--root",default=str(Path(__file__).resolve().parent.parent/".jarvis-control"))
    args=a.parse_args()
    try:
        if args.action=="status":print(status(args.root,args.kind))
        elif not args.client:raise ValueError("Provide Desktop OAuth client JSON")
        else:authorize(args.root,args.kind,args.client)
    except Exception:print("Не удалось подтвердить отдельное разрешение чтения.");return 1
    return 0
if __name__=="__main__":raise SystemExit(main())
