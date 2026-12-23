"""Owner-originated, typed cloud requests. Dot is the only external executor."""
from pathlib import Path
from contextlib import closing
import json,sqlite3,time,os,stat,re,secrets
ID=re.compile(r"^[A-Za-z0-9_-]{1,80}$")
def parse(message):
 if not isinstance(message,str):return None
 text=message.strip()
 if len(text)>4000:return None
 if not re.search(r"\b(?:если|можно ли|не надо|не меняй|не обновляй|не читай|как бы|почему)\b",text,re.I) and re.search(r"\b(?:прочитай|сверь|проверь|подними)\b.{0,1000}\b(?:репозитор\w*|чат\w*|переписк\w*)\b.{0,1000}\b(?:чек[ -]?лист|задач\w*)",text,re.I|re.S):
  return [{"kind":"review_checklist_sources"}]
 if len(text)>1000 or not re.match(r"^(?:(?:джарвис|пожалуйста)[,:]?\s+)*(?:подними|повысь|поставь|установи|измени|снизь|обнови|заполни|собери|найди|переведи|перемести)\b",text,re.I):return None
 if re.search(r"\b(если|когда|можно ли|потом|позже|не надо|не меняй|не обновляй|как бы|почему)\b",text,re.I) or text.startswith(("«",'"')):return None
 ops=[]
 stage=re.fullmatch(r"(?:переведи|перемести)\s+(?:этап|карточку)\s+(\d{1,4}\.\d{2})\s+в\s+(todo|to do|in process|testing|pending owner|pending constructor|done|backlog|тестирование|в работе|готово|ожидание владельца)[.! ]*",text,re.I)
 if stage:
  statuses={"todo":"To Do","to do":"To Do","in process":"In process","в работе":"In process","testing":"Testing","тестирование":"Testing","pending owner":"Pending (owner)","ожидание владельца":"Pending (owner)","pending constructor":"Pending (constructor)","done":"Done","готово":"Done","backlog":"Backlog"}
  return [{"kind":"move_trello_stage","stage":stage[1],"list":statuses[stage[2].strip().lower()]}]
 m=re.search(r"\b(?:подними|повысь|поставь|установи|измени|снизь|обнови)\s+(?:[\w-]+\s+){0,2}приоритет(?:\s+проекта)?\s*(?:до|на|в|=|:)\s*(\d{1,3})\b",text,re.I)
 if m:
  v=int(m[1])
  if not 0<=v<=99:raise ValueError("Приоритет должен быть целым числом от 0 до 99.")
  ops.append({"kind":"priority","value":v})
 if re.search(r"\b(?:заполни|обнови|собери)\s+(?:[\w-]+\s+){0,3}карточк\w*\b|\bнайди\b.{0,100}\b(?:драйв\w*|drive|миро|miro)\b|\bобнови\b.{0,60}\b(?:дизайн\w*|макет\w*)\b.{0,60}\b(?:миро|miro)\b",text,re.I):
  ops.append({"kind":"refresh_sources"})
 return ops or None
def iid(v):
 if not isinstance(v,str) or not ID.fullmatch(v):raise ValueError("Некорректный идентификатор")
 return v
class CloudOps:
 def __init__(self,path):
  self.path=Path(path)
  try:fd=os.open(self.path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600);os.close(fd)
  except FileExistsError:pass
  st=self.path.lstat()
  if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077:raise PermissionError("private db required")
  with closing(self.db()) as c:
   c.execute("CREATE TABLE IF NOT EXISTS cloud_ops(id TEXT PRIMARY KEY,project_id TEXT NOT NULL,project_name TEXT NOT NULL,body TEXT NOT NULL,ops TEXT NOT NULL,source TEXT NOT NULL,status TEXT NOT NULL,result TEXT,created REAL NOT NULL,updated REAL NOT NULL,token TEXT,lease REAL,checkpoint TEXT)")
   c.execute("BEGIN IMMEDIATE")
   try:
    if "checkpoint" not in {r[1] for r in c.execute("PRAGMA table_info(cloud_ops)")}:c.execute("ALTER TABLE cloud_ops ADD COLUMN checkpoint TEXT")
    c.execute("COMMIT")
   except Exception:c.execute("ROLLBACK");raise
 def db(self):
  c=sqlite3.connect(self.path,isolation_level=None,timeout=10);c.row_factory=sqlite3.Row;return c
 def expire(self,c):
  c.execute("UPDATE cloud_ops SET status='uncertain',result='Обработка прервалась. Проверьте результат во внешней системе перед повтором.',updated=?,token=NULL,lease=NULL WHERE status='running' AND lease<=?",(time.time(),time.time()))
 def submit(self,project_id,name,request_id,message):
  iid(project_id);iid(request_id);ops=parse(message)
  if not ops:raise ValueError("Нет поддерживаемой облачной команды")
  for o in ops:
   if o["kind"]=="review_checklist_sources":
    from project_checklist import feature_flags
    if not feature_flags(self.path.parent,project_id).get("source_review"):raise ValueError("Сверка репозитория и переписки ещё не настроена для этого проекта.")
   if o["kind"]=="move_trello_stage" and (not project_id.isdigit() or int(project_id)!=int(o["stage"].split(".")[0])):raise ValueError("Указанный этап не относится к открытому проекту")
  data=json.dumps(ops,ensure_ascii=False,separators=(",",":"));name=str(name)[:180];now=time.time()
  with closing(self.db()) as c:
   c.execute("BEGIN IMMEDIATE")
   try:
    r=c.execute("SELECT * FROM cloud_ops WHERE id=?",(request_id,)).fetchone()
    if r and (r["project_id"]!=project_id or r["body"]!=message or r["ops"]!=data):raise ValueError("ID уже используется")
    if not r:c.execute("INSERT INTO cloud_ops(id,project_id,project_name,body,ops,source,status,created,updated) VALUES(?,?,?,?,?,'owner_local_project_chat','queued',?,?)",(request_id,project_id,name,message,data,now,now))
    c.execute("COMMIT");return {"id":request_id,"cloud_pending":True}
   except Exception:c.execute("ROLLBACK");raise
 def view(self,project_id):
  iid(project_id)
  with closing(self.db()) as c:
   self.expire(c);rows=c.execute("SELECT id,project_id,body,ops,status,result,created,updated FROM cloud_ops WHERE project_id=? ORDER BY created DESC LIMIT 30",(project_id,)).fetchall()
  out=[]
  for r in rows:
   ops=json.loads(r["ops"]);actions=", ".join(("приоритет "+str(o["value"]) if o["kind"]=="priority" else "сохранить утверждённый файл" if o["kind"]=="save_artifact_drive" else "зарегистрировать утверждённый проект" if o["kind"]=="register_intake" else "добавить текст в паспорт" if o["kind"]=="append_passport" else "создать копию схемы Miro" if o["kind"]=="create_miro_diagram" else "перенести этап "+o["stage"] if o["kind"]=="move_trello_stage" else "сверить источники чек-листа" if o["kind"]=="review_checklist_sources" else "обновить источники Drive/Miro/Trello") for o in ops)
   status=r["status"];answer=r["result"] or ("Обработка через Dot выполняется." if status=="running" else "Принято в очередь Dot: "+actions+". Проверка до 30 минут. Пока во внешних системах ничего не изменено.")
   out.append({"id":r["id"],"project_id":r["project_id"],"body":r["body"],"answer":answer,"status":"done" if status not in ("blocked","uncertain") else "blocked","cloud_status":status,"cloud_pending":status in ("queued","running"),"created":r["created"],"updated":r["updated"]})
  return out
 def status(self):
  with closing(self.db()) as c:self.expire(c);return {r[0]:r[1] for r in c.execute("SELECT status,count(*) FROM cloud_ops GROUP BY status")}
 def claim(self):
  with closing(self.db()) as c:
   c.execute("BEGIN IMMEDIATE")
   try:
    self.expire(c)
    r=c.execute("SELECT * FROM cloud_ops WHERE status='queued' AND source IN ('owner_local_project_chat','owner_local_artifact','owner_local_intake','owner_local_change') ORDER BY created LIMIT 1").fetchone()
    if not r:c.execute("COMMIT");return None
    token=secrets.token_hex(24);c.execute("UPDATE cloud_ops SET status='running',token=?,lease=?,updated=? WHERE id=?",(token,time.time()+1200,time.time(),r["id"]));c.execute("COMMIT")
    return {"id":r["id"],"project_id":r["project_id"],"project_name":r["project_name"],"ops":json.loads(r["ops"]),"source":r["source"],"created":r["created"],"token":token}
   except Exception:c.execute("ROLLBACK");raise
 def checkpoint(self,id,token,value):
  iid(id)
  if not isinstance(value,dict) or len(json.dumps(value,ensure_ascii=False))>10000:raise ValueError("Некорректная контрольная точка")
  # Only verified references/identifiers from the trusted executor; never store credentials.
  if any(k not in ("project_id","passport_url","register_url","trello_urls","stage_ids","miro_url","note") for k in value):raise ValueError("Неизвестное поле")
  with closing(self.db()) as c:
   if c.execute("UPDATE cloud_ops SET checkpoint=?,lease=?,updated=? WHERE id=? AND token=? AND status='running' AND lease>?",(json.dumps(value,ensure_ascii=False),time.time()+1200,time.time(),id,token,time.time())).rowcount!=1:raise ValueError("Устаревшее подтверждение")
 def ack(self,id,token,state,result):
  iid(id)
  if state not in ("done","blocked","uncertain") or not isinstance(result,str) or not 0<len(result)<=4000:raise ValueError("Некорректный результат")
  with closing(self.db()) as c:
   if c.execute("UPDATE cloud_ops SET status=?,result=?,token=NULL,lease=NULL,updated=? WHERE id=? AND token=? AND status='running' AND lease>?",(state,result,time.time(),id,token,time.time())).rowcount!=1:raise ValueError("Устаревшее подтверждение")
