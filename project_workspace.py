"""Read-only Project Workspace composition; external systems remain source of truth."""
from urllib.parse import urlsplit
SECTIONS=("requirements","diagrams","roadmap","presentations","communications","risks","decisions","history")
KINDS={"passport":"requirements","specification":"requirements","backlog":"requirements","diagram":"diagrams","milestone":"roadmap","trello":"roadmap","presentation":"presentations","meeting":"communications","telegram":"communications","risk":"risks","decision":"decisions","change":"history"}
def safe_url(value):
    if not isinstance(value,str) or len(value)>2048 or any(c.isspace() or ord(c)<32 for c in value):return None
    try:
        x=urlsplit(value)
        if x.scheme!="https" or not x.hostname or x.username or x.password:return None
        return value
    except ValueError:return None
def text(value,max_length=240):
    return value.strip()[:max_length] if isinstance(value,str) else ""
def compose(project, references=(), decisions=()):
    """Compose existing project and authorized reference metadata only. No writes."""
    project_id=text(str(project.get("id","")),80)
    if not project_id or not text(project.get("name")):raise ValueError("project ID and name required")
    result={"id":project_id,"name":text(project.get("name")),"owner":text(project.get("owner")),"status":text(project.get("status")),"deadline":text(project.get("deadline")),"priority":text(str(project.get("priority",""))),"sections":{k:[] for k in SECTIONS},"decision_inbox":[]}
    seen=set()
    def add(kind,source,ref_id,title,url):
        section=KINDS.get(kind);link=safe_url(url)
        if not section or not source or not ref_id or not link or not title:return
        # One artifact reference per source / external ID, no duplicate content copies.
        key=(source,ref_id)
        if key in seen:return
        seen.add(key)
        result["sections"][section].append({"kind":kind,"source":source,"external_id":ref_id,"title":title,"url":link})
    if project.get("passport"):add("passport","registry",project_id+":passport","Паспорт проекта",project.get("passport"))
    for ref in references:
        if not isinstance(ref,dict) or str(ref.get("project_id",""))!=project_id:continue
        add(text(ref.get("kind")),text(ref.get("source"),80),text(ref.get("external_id"),160),text(ref.get("title")),ref.get("url"))
    decided=set()
    for d in decisions:
        if not isinstance(d,dict) or str(d.get("project_id",""))!=project_id:continue
        ident=text(d.get("id"),120); question=text(d.get("question"),600); source=safe_url(d.get("source_url"))
        status=d.get("status")
        if not ident or ident in decided or not question or not source or status not in ("proposed","approved","rejected","deferred"):continue
        decided.add(ident)
        if status=="proposed":
            result["decision_inbox"].append({"id":ident,"question":question,"source_url":source,"reason":text(d.get("reason"),600),"status":status})
    result["section_counts"]={k:len(v) for k,v in result["sections"].items()}
    return result
