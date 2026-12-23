"""New project intake planning. Pure, no registry/Trello/Miro writes."""
import hashlib,json
from project_workspace import safe_url
from role_workflow import snapshot,check_snapshot,focus_label,ROLE_SKILLS
def field(d,k):
    v=d.get(k)
    return v.strip()[:1200] if isinstance(v,str) else ""
REQUIRED={"name":"Как называется проект?","problem":"Что происходит сейчас и какую проблему решаем?","goal":"Какой результат нужен?","owner":"Кто принимает результат?","scope_in":"Что входит в проект?","scope_out":"Что точно не входит?"}
OPTIONAL={"metric":"Как измерим успех?","deadline":"Есть ли подтверждённый срок?","participants":"Кто нужен для реализации и согласования?"}
def build(data,workflow=None):
    if not isinstance(data,dict):raise ValueError("intake object required")
    workflow=check_snapshot(workflow) if workflow is not None else snapshot()
    config=workflow["config"]
    known={k:field(data,k) for k in (*REQUIRED,*OPTIONAL)}
    sources=[x for x in (data.get("sources",[]) if isinstance(data.get("sources",[]),list) else []) if safe_url(x)]
    missing=[{"field":k,"question":q} for k,q in REQUIRED.items() if not known[k]]
    open_questions=[{"field":k,"question":q} for k,q in OPTIONAL.items() if not known[k]]
    # Proposed artifacts only, no placeholders written to external systems.
    requested=data.get("artifacts",[])
    if not isinstance(requested,list):requested=[]
    supported={"bpmn","as-is-to-be","user-flow","use-cases","dfd","decision-table","technical-diagram","prototype","presentation"}
    chosen=sorted({x for x in requested if isinstance(x,str) and x in supported})
    # Protected phase order. Only the BA/PO dependency relation is editable.
    requirements={"id":"requirements","role":"ba","result":"Confirmed rules, exceptions, open questions and acceptance","depends":["intake"]}
    product={"id":"product","role":"po","result":"Problem, hypothesis, outcome and priorities","depends":["intake"]}
    middle=[requirements,product]
    if config["handoff"]=="ba_then_po":product["depends"].append("requirements")
    elif config["handoff"]=="po_then_ba":
        requirements["depends"].append("product");middle=[product,requirements]
    steps=[
      {"id":"intake","role":"architect","result":"Scope and source validation","depends":[]},
      *middle,
      {"id":"roadmap","role":"pm","result":"Stages, stakeholders, dependencies and risks","depends":["requirements","product"]},
    ]
    ba={"bpmn","as-is-to-be","user-flow","use-cases","dfd","decision-table"}
    for name in chosen:
        if name in ba:role,depends="ba",["requirements"]
        elif name=="technical-diagram":role,depends="architect",["requirements"]
        elif name=="prototype":role,depends="po",["requirements","product"]
        else:role,depends="secretary",["roadmap"]
        steps.append({"id":"artifact-"+name,"role":role,"result":name,"depends":list(dict.fromkeys(depends+["roadmap"]))})
    steps.append({"id":"qa","role":"qa","result":"Acceptance tests, negative scenarios and traceable expected outcomes from BA, PO and PM deliverables; flag missing criteria as questions","depends":[x["id"] for x in steps]})
    last=[x["id"] for x in steps]
    steps.append({"id":"review","role":"independent-review","result":"Source and consistency check","depends":last})
    steps.append({"id":"owner-confirmation","role":"owner","result":"Explicit scope and artifact approval","depends":["review"]})
    for step in steps:
        role=step["role"]
        if role in ROLE_SKILLS:step["skill"]=workflow["profiles"][role]["skill"]
        if role in config["focus"]:step["focus"]=config["focus"][role];step["focus_label"]=focus_label(role,step["focus"])
    v={"workflow":workflow,"fields":known,"sources":list(dict.fromkeys(sources)),"missing_required":missing,"open_questions":open_questions,"proposed_artifacts":chosen,"steps":steps,"status":"needs_input" if missing else "ready_for_owner_review"}
    raw=json.dumps(v,ensure_ascii=False,sort_keys=True,separators=(",",":"));v["revision"]=hashlib.sha256(raw.encode()).hexdigest()
    return v
def authorize_plan(plan,expected_revision,approval_reference):
    """Explicit approval reference must come from the trusted owner-review flow."""
    raw=json.dumps({k:v for k,v in plan.items() if k != "revision"},ensure_ascii=False,sort_keys=True,separators=(",",":"))
    if hashlib.sha256(raw.encode()).hexdigest()!=expected_revision:raise ValueError("plan changed since review")
    if plan.get("status")!="ready_for_owner_review" or plan.get("missing_required") or plan.get("revision")!=expected_revision or not isinstance(approval_reference,str) or not approval_reference.strip():raise ValueError("current owner-approved scope required")
    return {"revision":expected_revision,"approval_reference":approval_reference,"status":"approved_for_execution","steps":plan["steps"]}

def verify_frozen_plan(plan):
    """Reject malformed or edited versioned route even if someone recomputed its hash."""
    if not isinstance(plan,dict) or "workflow" not in plan:raise ValueError("Обновите маршрут старого черновика")
    expected=build(plan["fields"]|{"sources":plan["sources"],"artifacts":plan["proposed_artifacts"]},check_snapshot(plan["workflow"]))
    if expected!=plan:raise ValueError("Состав маршрута не соответствует проверенному шаблону")
    return plan
