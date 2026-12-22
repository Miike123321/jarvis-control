"""Structured versioned diagram draft operations. No external diagram writes."""
from copy import deepcopy
import math,re
from project_workspace import safe_url
ID=re.compile(r"^[a-zA-Z0-9_-]{1,64}$")
KINDS={"start","end","action","decision","actor","system","data","note"}
def identifier(s):
    if not isinstance(s,str) or not ID.fullmatch(s):raise ValueError("invalid element ID")
    return s
def caption(s,maximum=400):
    if not isinstance(s,str) or len(s)>maximum:raise ValueError("invalid label")
    return s.strip()
def node(raw):
    if not isinstance(raw,dict) or set(raw)-{"id","kind","label","x","y","source"}:raise ValueError("unknown node field")
    k=raw.get("kind")
    if k not in KINDS:raise ValueError("unknown node kind")
    result={"id":identifier(raw.get("id")),"kind":k,"label":caption(raw.get("label",""))}
    for key in ("x","y"):
        x=raw.get(key,0)
        if isinstance(x,bool) or not isinstance(x,(int,float)) or not math.isfinite(x) or abs(x)>100000:raise ValueError("invalid position")
        result[key]=x
    if raw.get("source"):
        if not safe_url(raw["source"]):raise ValueError("invalid source link")
        result["source"]=raw["source"]
    return result
def edge(raw,nodes):
    if not isinstance(raw,dict) or set(raw)-{"id","from","to","label"}:raise ValueError("unknown edge field")
    a,b=identifier(raw.get("from")),identifier(raw.get("to"))
    if a not in nodes or b not in nodes:raise ValueError("dangling edge")
    return {"id":identifier(raw.get("id")),"from":a,"to":b,"label":caption(raw.get("label",""))}
def create(kind,title,nodes,edges):
    if kind not in {"as-is","to-be","bpmn","user-flow","use-case","dfd","custom"}:raise ValueError("unknown diagram type")
    n={};e={}
    for raw in nodes:
        value=node(raw)
        if value["id"] in n:raise ValueError("duplicate node")
        n[value["id"]]=value
    for raw in edges:
        value=edge(raw,n)
        if value["id"] in e:raise ValueError("duplicate edge")
        e[value["id"]]=value
    return {"kind":kind,"title":caption(title),"revision":1,"status":"draft","nodes":list(n.values()),"edges":list(e.values())}
def edit(graph,expected_revision,operations):
    if graph.get("revision")!=expected_revision:raise ValueError("revision conflict")
    if not isinstance(operations,list) or not operations:raise ValueError("no operations")
    base=deepcopy(graph);n={x["id"]:x for x in base["nodes"]};e={x["id"]:x for x in base["edges"]};changes=[]
    for op in operations:
        if not isinstance(op,dict):raise ValueError("invalid operation")
        kind=op.get("op")
        if kind=="upsert_node":
            val=node(op.get("value"));key=val["id"];before=n.get(key)
            n[key]=val;changes.append({"op":kind,"id":key,"before":before,"after":val})
        elif kind=="upsert_edge":
            val=edge(op.get("value"),n);key=val["id"];before=e.get(key)
            e[key]=val;changes.append({"op":kind,"id":key,"before":before,"after":val})
        elif kind=="remove_edge":
            key=identifier(op.get("id"))
            if key not in e:raise ValueError("missing edge")
            changes.append({"op":kind,"id":key,"before":e.pop(key)})
        elif kind=="remove_node":
            key=identifier(op.get("id"))
            if key not in n:raise ValueError("missing node")
            if any(x["from"]==key or x["to"]==key for x in e.values()):raise ValueError("remove linked edges explicitly before node")
            changes.append({"op":kind,"id":key,"before":n.pop(key)})
        else:raise ValueError("unknown operation")
    base.update(nodes=list(n.values()),edges=list(e.values()),revision=expected_revision+1,status="draft")
    return {"draft":base,"diff":changes}
