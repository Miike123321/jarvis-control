"""Versioned, local-only intake routing. No external tools or raw profile prompts."""
from __future__ import annotations
import hashlib,json,sqlite3,stat,os,time
from pathlib import Path
from contextlib import closing

ROLE_SKILLS={"architect":"jarvis-architect","ba":"jarvis-ba","po":"jarvis-po","pm":"jarvis-pm","secretary":"jarvis-secretary","qa":"jarvis-qa-builtin","independent-review":"independent-provider-gate"}
ROLE_PROFILE_IDS={r:r for r in ROLE_SKILLS if r!="qa"}|{"independent-review":"optimizer"}
HANDOFFS={
    "parallel":"BA и PO после архитектора (независимые задачи)",
    "ba_then_po":"BA → PO: бизнес-правила до продуктовых приоритетов",
    "po_then_ba":"PO → BA: продуктовые границы до детализации требований",
}
FOCUSES={
    "architect":{"standard":"Обычный архитектурный анализ","integration":"Границы систем, владельцы данных, зависимости интеграций"},
    "ba":{"standard":"Обычный бизнес-анализ","exceptions":"Исключения, негативные сценарии, проверяемые условия приёмки"},
    "po":{"standard":"Обычный продуктовый анализ","priorities":"MVP, приоритеты, измеримый результат и отложенный объём"},
    "pm":{"standard":"Обычное планирование","risks":"Блокеры, зависимости, ответственные, порядок этапов"},
    "secretary":{"standard":"Обычная документация","evidence":"Кратко, только проверенные источники и решения"},
    "qa":{"standard":"Критерии приёмки и негативные сценарии","regression":"Граничные случаи и сценарии регрессии"},
}
def canonical(v):return json.dumps(v,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False)
def digest(v):return hashlib.sha256(canonical(v).encode()).hexdigest()
def make_config(version,handoff,focus):
    if type(version) is not int or version<0 or not isinstance(handoff,str) or handoff not in HANDOFFS:
        raise ValueError("Неверная версия или порядок ролей")
    if not isinstance(focus,dict) or set(focus)!=set(FOCUSES) or any(not isinstance(v,str) or v not in FOCUSES[r] for r,v in focus.items()):
        raise ValueError("Выберите только предусмотренные фокусы ролей")
    data={"schema":1,"version":version,"handoff":handoff,"focus":dict(focus)}
    return data|{"digest":digest(data)}
def default_config():
    return make_config(0,"parallel",{r:"standard" for r in FOCUSES})
def check_config(config):
    if not isinstance(config,dict) or set(config)!={"schema","version","handoff","focus","digest"} or config["schema"]!=1:raise ValueError("Некорректная версия маршрута")
    checked=make_config(config["version"],config["handoff"],config["focus"])
    if checked!=config:raise ValueError("Хэш маршрута не совпадает")
    return checked

def default_profiles():
    return {r:{"enabled":True,"skill":skill,"local_skill_present":False} for r,skill in ROLE_SKILLS.items()}
def read_profiles(db):
    """Only the existing enabled bit and presence of known local skill. No raw notes/instructions."""
    path=Path(db).parent/"state.sqlite";profiles=default_profiles()
    skills=Path(db).parent.parent/".agents"/"skills"
    for r,skill in ROLE_SKILLS.items():
        if r not in ("independent-review","qa"):
            f=skills/skill/"SKILL.md"
            profiles[r]["local_skill_present"]=bool(f.is_file() and not f.is_symlink())
    if not os.path.lexists(path):return profiles
    st=path.lstat()
    if path.is_symlink() or not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077:raise ValueError("Небезопасный локальный профиль ролей")
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True,timeout=3)) as c:
        c.row_factory=sqlite3.Row
        if not c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='profiles'").fetchone():return profiles
        ids=tuple(ROLE_PROFILE_IDS.values());q=",".join("?" for _ in ids)
        rows=c.execute("SELECT id,json_type(config,'$.enabled') AS kind,json_extract(config,'$.enabled') AS enabled FROM profiles WHERE id IN ("+q+")",ids)
        byid={v:k for k,v in ROLE_PROFILE_IDS.items()}
        for row in rows:
            if row["kind"] not in ("true","false"):raise ValueError("Некорректный локальный профиль ролей")
            profiles[byid[row["id"]]]["enabled"]=bool(row["enabled"])
    return profiles

def snapshot(config=None,profiles=None):
    config=check_config(default_config() if config is None else config)
    profiles=default_profiles() if profiles is None else profiles
    if not isinstance(profiles,dict) or set(profiles)!=set(ROLE_SKILLS):raise ValueError("Некорректные профили ролей")
    for r,p in profiles.items():
        if not isinstance(p,dict) or set(p)!={"enabled","skill","local_skill_present"} or type(p["enabled"]) is not bool or type(p["local_skill_present"]) is not bool or p["skill"]!=ROLE_SKILLS[r]:
            raise ValueError("Некорректный профиль роли")
    data={"config":config,"profiles":profiles}
    return data|{"digest":digest(data)}
def check_snapshot(data):
    if not isinstance(data,dict) or set(data)!={"config","profiles","digest"}:raise ValueError("Неверный срез маршрута")
    checked=snapshot(data["config"],data["profiles"])
    if checked!=data:raise ValueError("Хэш среза маршрута не совпадает")
    return checked

def focus_label(role,focus):
    if role not in FOCUSES:return ""
    if not isinstance(focus,str) or focus not in FOCUSES[role]:raise ValueError("Неподдерживаемый фокус")
    return FOCUSES[role][focus]

def validate_enabled(plan):
    route=check_snapshot(plan["workflow"])
    required={step["role"] for step in plan["steps"] if step["role"] in ROLE_SKILLS}
    unavailable=sorted(r for r in required if not route["profiles"][r]["enabled"])
    if unavailable:raise ValueError("Роли отключены в локальных профилях: "+", ".join(unavailable))

class WorkflowStore:
    def __init__(self,path):self.path=Path(path)
    def connect(self):
        c=sqlite3.connect(self.path,timeout=5,isolation_level=None);c.row_factory=sqlite3.Row;return c
    def init(self,c):
        c.execute("CREATE TABLE IF NOT EXISTS role_workflow_versions(version INTEGER PRIMARY KEY,config TEXT NOT NULL,created REAL NOT NULL)")
    def current(self,c=None):
        if c is None:
            with closing(self.connect()) as con:self.init(con);return self.current(con)
        row=c.execute("SELECT config FROM role_workflow_versions ORDER BY version DESC LIMIT 1").fetchone()
        return check_config(json.loads(row["config"])) if row else default_config()
    def get(self):
        return snapshot(self.current(),read_profiles(self.path))
    def info(self):
        return {"workflow":self.get(),"handoff_options":HANDOFFS,"focus_options":FOCUSES}
    def save(self,expected_version,expected_digest,handoff,focus):
        with closing(self.connect()) as c:
            self.init(c);c.execute("BEGIN IMMEDIATE")
            try:
                current=self.current(c)
                if type(expected_version) is not int or expected_version!=current["version"] or expected_digest!=current["digest"]:
                    raise ValueError("Версия маршрута изменилась, обновите редактор")
                new=make_config(current["version"]+1,handoff,focus)
                if current["handoff"]!=new["handoff"] or current["focus"]!=new["focus"]:
                    c.execute("INSERT INTO role_workflow_versions VALUES(?,?,?)",(new["version"],canonical(new),time.time()))
                c.execute("COMMIT")
            except Exception:c.execute("ROLLBACK");raise
        return self.info()
