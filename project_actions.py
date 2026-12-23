"""Owner action routing: checked, typed local operations; no model or external writes."""
import re
from project_checklist import Store,feature_flags
NEG=re.compile(r"\b(?:не надо|не нужно|не создавай|не добавляй|не открывай|можно ли|стоит ли|почему|как бы)\b",re.I)
VERB=re.compile(r"\b(?:добавь|создай|сделай|выпиши|запиши|заполняй|заполни|открой|покажи|подними|обнови)\b",re.I)
FOLLOW=re.compile(r"^(?:да(?: давай)?|давай|дальше|записывай и делай|делай|запиши)[.! )]*$",re.I)
def parse(message,previous=()):
 if not isinstance(message,str) or not message.strip() or len(message)>4000:return None
 text=message.strip()
 if NEG.search(text) or text.startswith(("«",'"')):return None
 from cloud_project_ops import parse as cloud_parse
 if FOLLOW.fullmatch(text):
  for m in reversed(list(previous)[-6:]):
   if any(x["kind"]=="review_checklist_sources" for x in (cloud_parse(m) or [])):return {"kind":"open","tab":"checklist"}
   action=parse(m)
   if action and action.get("kind")=="open":return action
  return None
 if any(x["kind"]=="review_checklist_sources" for x in (cloud_parse(text) or [])):return None
 m=re.fullmatch(r"(?:добавь|создай)\s+(?:пункт|задачу)\s+(?:в\s+)?чек[ -]?лист\s*:\s*(.{1,1200})",text,re.I|re.S)
 if m:return {"kind":"add","tab":"checklist","text":m[1].strip()}
 if not VERB.search(text):return None
 if re.search(r"чек[ -]?лист",text,re.I) and re.search(r"вкладк|раздел|чек[ -]?лист",text,re.I):return {"kind":"open","tab":"checklist"}
 if re.search(r"дизайн|макет",text,re.I) and re.search(r"вкладк|раздел|покажи|открой|подними",text,re.I):return {"kind":"open","tab":"designs"}
 return None
def execute(root,pid,action,bundle):
 tab=action["tab"];features=feature_flags(root,pid)
 if not features.get(tab):return {"answer":"Этот раздел пока не включён для данного проекта.","open_tab":None}
 if tab=="checklist":
  store=Store(root);v=store.view(pid)
  if action["kind"]=="add":
   text=action["text"]
   if not any(x["text"]==text and not x.get("archived") for x in v["items"]):
    v=store.apply({"project_id":pid,"revision":v["revision"],"action":"add","fields":{"text":text,"group":"Добавлено владельцем"}})
    answer="Пункт добавлен в чек-лист. "
   else:answer="Такой пункт уже есть; дубль не создал. "
  else:answer="Открываю сохранённый чек-лист. "
  count=sum(not x.get("archived") for x in v["items"])
  return {"answer":answer+str(count)+" активных пунктов, редакция "+str(v["revision"])+". Описание, правки, критерии, ответственные и статусы редактируются в карточке. Внешние документы не изменял.","open_tab":"checklist"}
 blocks=(bundle or {}).get("sections",{});design=blocks.get("designs") or [x for x in blocks.get("presentations",[]) if isinstance(x,dict) and re.search(r"макет|дизайн|design",str(x.get("title","")),re.I)]
 slides=sum(len(x.get("slides",[])) for x in design);refs=sum(len(x.get("links",[])) for x in design)
 return {"answer":"Открываю сохранённые дизайны: "+str(slides)+" превью, "+str(refs)+" ссылок. Используются материалы из карточки, оригиналы не меняю."+(" Последняя сверка Miro: "+str((bundle or {}).get("designs_verified_at",""))[:10]+"." if (bundle or {}).get("designs_verified_at") else ""), "open_tab":"designs"}
