"""Deterministic route selection and honest, numeric-only operational metrics."""
import re,sqlite3,os,stat,time,json
from pathlib import Path
from contextlib import closing
from cloud_project_ops import parse
FIELD_PATTERNS=[
 ("priority","Приоритет",r"^(?:(?:какой|какая|сколько|покажи|назови)\s+)?(?:сейчас\s+)?приоритет(?:\s+(?:этого\s+)?проекта)?[?.! ]*$"),
 ("status","Статус",r"^(?:(?:какой|покажи|назови)\s+)?(?:текущий\s+)?статус(?:\s+(?:этого\s+)?проекта)?[?.! ]*$"),
 ("deadline","Дедлайн",r"^(?:(?:какой|когда|покажи|назови)\s+)?(?:дедлайн|срок)(?:\s+(?:этого\s+)?проекта)?[?.! ]*$"),
 ("owner","Заказчик / приёмка",r"^(?:(?:кто|какой|покажи|назови)\s+)?(?:заказчик|владелец|принимает результат)(?:\s+(?:этого\s+)?проекта)?[?.! ]*$"),
]
COMPLEX=re.compile(r"\b(?:создай|сделай|подготовь|напиши|сформируй|измени|обнови|исправь|проверь|перепиши|нарисуй|архитектур\w*|код\w*|тз|паспорт\w*|презентаци\w*|диаграмм\w*|интеграц\w*|bpmn|api|разработ\w*|оцени|оценк\w*|сравни)\b",re.I)
SIMPLE=re.compile(r"\b(?:кратко|суммируй|сводка|резюме|перескажи|какие блокеры|что осталось|что сейчас|что по|объясни простыми словами|расскажи|напомни)\b",re.I)
def choose(message,ctx):
 if parse(message):return ("cloud","точная команда источникам",None)
 clean=message.strip().casefold()
 for k,label,pattern in FIELD_PATTERNS:
  if re.fullmatch(pattern,clean):
   value=str(ctx.get(k) or "").strip()
   if not value or value in ("-----","Уточнить","Требует назначения"):value="Не подтверждено / нужно уточнить"
   return ("direct","проверяемое поле локального реестра",f"{label}: {value}.\nСрез реестра: {ctx.get('registry_read_at') or 'дата не указана'}.")
 if COMPLEX.search(message):return ("codex","сложная задача или значимый документ",None)
 if len(message)<=500 and (SIMPLE.search(message) or (len(message)<=180 and message.rstrip().endswith("?"))):return ("qwen","короткий вопрос или сводка без внешних действий",None)
 return ("codex","неоднозначный запрос — требуется сильная модель",None)
class Routes:
 def __init__(self,root):
  self.root=Path(root);p=self.root/"route-events.sqlite"
  try:fd=os.open(p,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600);os.close(fd)
  except FileExistsError:pass
  st=p.lstat()
  if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077:raise PermissionError("private route DB required")
  self.path=p
  with closing(sqlite3.connect(p)) as c:c.execute("CREATE TABLE IF NOT EXISTS events(id TEXT PRIMARY KEY,project_id TEXT NOT NULL,route TEXT NOT NULL,reason TEXT NOT NULL,created REAL NOT NULL)")
 def record(self,id,project_id,route,reason):
  if route not in ("direct","qwen","codex","cloud"):raise ValueError("invalid route")
  with closing(sqlite3.connect(self.path)) as c, c:c.execute("INSERT OR IGNORE INTO events VALUES(?,?,?,?,?)",(id,project_id,route,reason,time.time()))
 def metrics(self):
  with closing(sqlite3.connect(self.path)) as c:rows=c.execute("SELECT route,count(*) FROM events WHERE created>? GROUP BY route",(time.time()-86400,)).fetchall()
  calls={k:int(v) for k,v in rows};gateway={}
  p=self.root/"gateway.sqlite"
  if p.exists():
   try:
    with closing(sqlite3.connect(p.as_uri()+"?mode=ro",uri=True,timeout=2)) as c:
     for route,status,usage in c.execute("SELECT route,status,usage FROM gateway_usage WHERE created>?",(time.time()-86400,)):
      x=gateway.setdefault(route,{"jobs":0,"completed":0,"tokens":0,"token_samples":0});x["jobs"]+=1;x["completed"]+=int(status=="done")
      try:
       u=json.loads(usage or "{}");t=u.get("total_tokens");t=t if type(t) is int else u.get("input_tokens",0)+u.get("output_tokens",0) if type(u.get("input_tokens")) is int and type(u.get("output_tokens")) is int else None
       if type(t) is int and t>=0:x["tokens"]+=t;x["token_samples"]+=1
      except (ValueError,TypeError):pass
   except sqlite3.Error:pass
  from model_execution import metrics as model_metrics
  return {"routes_24h":calls,"gateway_24h":gateway,"model_execution_24h":model_metrics(self.root),"local_or_script":calls.get("direct",0)+calls.get("qwen",0)+calls.get("cloud",0),"billing":"Без дополнительных модельных API; стоимость подписок не распределяется на запросы."}
