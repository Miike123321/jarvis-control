"""Deterministic decision gate for drafts and cross-provider audit results."""
import hashlib,json,re
from project_workspace import safe_url
PROVIDERS={"codex":"openai","chatgpt":"openai","gemini":"google","claude":"anthropic"}
def digest(text,claims=()):
    if not isinstance(text,str) or not text.strip():raise ValueError("draft required")
    return hashlib.sha256(json.dumps({"body":text,"claims":claims},ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()).hexdigest()
def local_claim_checks(claims):
    issues=[];seen=set()
    for i,c in enumerate(claims or []):
        if not isinstance(c,dict):issues.append({"field":i,"severity":"block","reason":"invalid claim"});continue
        t=c.get("text","");status=c.get("status");normalized=" ".join(t.lower().split()) if isinstance(t,str) else ""
        if not normalized:issues.append({"field":i,"severity":"block","reason":"missing claim text"});continue
        if normalized in seen:issues.append({"field":i,"severity":"block","reason":"duplicate claim"})
        seen.add(normalized)
        if status not in {"fact","approved_requirement","proposal","unknown"}:
            issues.append({"field":i,"severity":"block","reason":"claim status is not explicit"})
        if status in {"fact","approved_requirement"} and not safe_url(c.get("source_url")):
            issues.append({"field":i,"severity":"block","reason":"confirmed claim missing verified source reference"})
        if status=="approved_requirement" and not isinstance(c.get("acceptance"),str) or status=="approved_requirement" and not c.get("acceptance","").strip():
            issues.append({"field":i,"severity":"block","reason":"requirement missing acceptance criterion"})
    return issues
def new_review(author,body,claims):
    if author not in PROVIDERS:raise ValueError("unknown author")
    checks=local_claim_checks(claims)
    return {"author":author,"revision":digest(body,claims),"attempt":1,"local_issues":checks,"status":"local_blocked" if checks else "awaiting_peer_review","peer_issues":[]}
def peer_result(case,reviewer,revision,issues):
    if case["status"]!="awaiting_peer_review" or revision!=case["revision"]:raise ValueError("current locally valid draft required")
    if reviewer not in PROVIDERS or PROVIDERS[reviewer]==PROVIDERS[case["author"]]:raise ValueError("independent provider required")
    if not isinstance(issues,list):raise ValueError("structured issues required")
    safe=[]
    for issue in issues:
        if not isinstance(issue,dict) or issue.get("severity") not in {"block","suggestion"} or not isinstance(issue.get("fragment"),str) or not isinstance(issue.get("reason"),str) or not issue["reason"].strip():raise ValueError("incomplete review issue")
        safe.append({"severity":issue["severity"],"fragment":issue["fragment"][:500],"reason":issue["reason"][:500]})
    blocked=any(x["severity"]=="block" for x in safe)
    return dict(case,reviewer=reviewer,peer_issues=safe,status=("needs_revision" if case["attempt"]==1 else "owner_decision") if blocked else "ready_for_owner_approval")
def revise(case,body,claims):
    if case["status"] not in {"needs_revision","local_blocked"} or case["attempt"]>=2:raise ValueError("bounded revision already used")
    updated=new_review(case["author"],body,claims);updated["attempt"]=case["attempt"]+1
    if updated["local_issues"]:updated["status"]="owner_decision"
    return updated
def may_apply(case,revision,approval_reference):
    return case.get("status")=="ready_for_owner_approval" and case.get("revision")==revision and isinstance(approval_reference,str) and bool(approval_reference.strip())
