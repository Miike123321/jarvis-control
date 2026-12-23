"""Read-only Setup Wizard probes. No inference calls, token reads, or writes."""
from __future__ import annotations
import os, shutil, subprocess, sys
from datetime import datetime,timezone
from pathlib import Path

def find_cli(name):
    result=shutil.which(name)
    if result: return result
    for root in (Path.home()/".local/bin",Path("/opt/homebrew/bin"),Path("/usr/local/bin")):
        path=root/name
        if path.is_file() and os.access(path,os.X_OK): return str(path)
    return None

def run_auth(argv):
    env={k:v for k,v in os.environ.items() if k not in {"OPENAI_API_KEY","GEMINI_API_KEY","GOOGLE_API_KEY","ANTHROPIC_API_KEY"}}
    try:
        return subprocess.run(argv,cwd="/tmp",env=env,capture_output=True,text=True,timeout=8,check=False)
    except (OSError,subprocess.TimeoutExpired):
        return None

def snapshot(*, locate=find_cli, runner=run_auth, version=sys.version_info, root=None):
    steps={}
    node=locate("node")
    device=version[:2]>=(3,10) and bool(node)
    steps["device-readiness"]={"status":"connected" if device else "blocked","summary":"Local Python and Node found." if device else "Local Python or Node prerequisite needs attention."}
    def status(name, args, marker):
        cli=locate(name)
        if not cli: return False
        r=runner([cli]+args)
        return bool(r and r.returncode==0 and marker in (r.stdout+" "+r.stderr).lower())
    c=status("codex",["login","status"],"logged in using chatgpt")
    g=status("agy",["login","--status"],"google oauth")
    steps["ai-login"]={"status":"connected" if c and g else "blocked","summary":("Codex: "+("signed in" if c else "not verified")+". Gemini: "+("signed in" if g else "not verified")+".")}
    for key in ("telegram","integrations","gateway-watch","diagnostic-review","launch"):
        steps[key]={"status":"unknown","summary":"This adapter is not implemented yet; no connection or launch claimed."}
    if root is not None:
        enrich(steps,Path(root),locate=locate,runner=runner)
    return {"backendAvailable":True,"backendHealth":{"status":"ok","checkedAt":datetime.now(timezone.utc).isoformat()},"steps":steps}

# Local integration probes never return account identifiers, secrets, or message content.
import json,sqlite3,time,urllib.request,stat
from contextlib import closing
def metadata(path,table="watch_meta",key="key",value="value"):
    p=Path(path);st=p.lstat()
    if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077:raise ValueError("private state required")
    with closing(sqlite3.connect(p.resolve().as_uri()+"?mode=ro",uri=True,timeout=2)) as c:
        return dict(c.execute(f"SELECT {key},{value} FROM {table}"))
def health_gateway():
    try:
        with urllib.request.urlopen("http://127.0.0.1:8766/health",timeout=2) as r:
            d=json.load(r);return d.get("mode")=="local-subscription-agent-gateway" and d.get("status")=="ok"
    except Exception:return False
def facts(root,*,gateway=health_gateway,clock=time.time):
    from drive_oauth import status as drive_status
    now=clock();state={}
    try:
        m=metadata(root/"watch.sqlite");h=json.loads(m.get("health","{}"));semantic=json.loads(m.get("semantic_status","{}"))
        state["watch"]=m.get("enabled")=="1" and h.get("state") in ("listening","paused_for_collector") and now-float(h.get("at",0))<90
        state["watch_enabled"]=m.get("enabled")=="1";state["allowed"]=int(h.get("allowed",0))
        state["friday_watch"]=m.get("delivery_mode")=="friday" and now-float(m.get("delivery_heartbeat","0"))<30
        state["local_model"]=semantic.get("state")=="ready" and now-float(semantic.get("at",0))<180
    except Exception:state.update(watch=False,watch_enabled=False,allowed=0,friday_watch=False,local_model=False)
    try:
        m=metadata(Path.home()/".jarvis-friday/friday.sqlite","meta","k","v")
        state["friday"]=now-float(m.get("heartbeat","0"))<120 and m.get("state") in ("ready","thinking")
    except Exception:state["friday"]=False
    state["gateway"]=bool(gateway());state["drive"]=drive_status(root).get("status","unknown")
    return state
def enrich(steps,root,*,locate,runner):
    f=facts(root)
    gh=locate("gh");r=runner([gh,"auth","status"]) if gh else None
    github=bool(r and r.returncode==0 and "logged in to github.com" in (r.stdout+" "+r.stderr).lower())
    steps["telegram"]={"status":"connected" if f["watch"] else "disconnected","summary":"Collector/Watch: "+str(f["allowed"])+" разрешённых чатов." if f["watch"] else "Watch не подтвердил активное подключение.","details":["Пятница: "+("онлайн" if f["friday"] else "не подтверждена"),"Уведомления: "+("Пятница" if f["friday_watch"] else "не подтверждены")]}
    steps["ai-login"]["details"]=["Qwen3 4B: "+("локальная модель готова" if f["local_model"] else "фоновая модель не подтверждена"),"Только подписочные CLI; платный API не используется."]
    drive=f["drive"];label={"connected":"проверен","configured_unverified":"требуется проверка","authorizing":"ожидается согласие","not_connected":"нужен OAuth Desktop Client","blocked":"доступ заблокирован"}.get(drive,"не проверен")
    steps["integrations"]={"status":"connected" if drive=="connected" and github else "disconnected","summary":"Google Drive (файлы приложения): "+label+"; GitHub: "+("авторизован" if github else "не подтверждён")+".","details":["7/7 относится к основным шагам. Trello, Miro, Gmail, Calendar, Neon, Fathom: отдельные адаптеры этой проверкой не подтверждены.","Google Drive нужен только для внешнего сохранения файлов; локальный Control остаётся доступен."]}
    core=f["gateway"] and f["watch"]
    steps["gateway-watch"]={"status":"connected" if core else "disconnected","summary":"Gateway: "+("онлайн" if f["gateway"] else "остановлен")+"; Watch: "+("онлайн" if f["watch"] else "пауза/нет связи")+".","details":["Пятница: "+("доставка проверена" if f["friday_watch"] else "доставка не подтверждена"),"Сервис работает локально, без Hetzner и платных модельных API."]}
    ready=core and all(steps[k]["status"]=="connected" for k in ("device-readiness","ai-login"))
    steps["diagnostic-review"]={"status":"connected" if ready else "blocked","summary":"Основные компоненты проверены. Независимые интеграции можно подключить позже." if ready else "Сначала проверьте обязательные сервисы."}
    steps["launch"]={"status":"connected" if ready else "blocked","summary":"JARVIS Control запущен; Gateway и Watch готовы." if ready else "Control доступен, но не все основные сервисы готовы."}
    return f
def action(root,command,*,runner=subprocess.run):
    """Fixed local controls; no shell input, no account or secret modifications."""
    if command not in ("start","stop"):raise ValueError("Неизвестная команда")
    root=Path(root)
    from watch_runtime import WatchStore
    store=WatchStore(root/"watch.sqlite")
    uid=os.getuid();label="gui/"+str(uid)+"/com.jarvis.gateway"
    plist=Path.home()/"Library/LaunchAgents/com.jarvis.gateway.plist"
    def run(args):return runner(args,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=10,check=False)
    if command=="stop":
        db=root/"gateway.sqlite"
        if db.exists():
            with closing(sqlite3.connect(db.resolve().as_uri()+"?mode=ro",uri=True,timeout=2)) as c:
                if c.execute("SELECT 1 FROM gateway_requests WHERE status='running' LIMIT 1").fetchone():raise ValueError("Gateway выполняет запрос. Дождитесь завершения.")
        store.set_meta("enabled","0")
        if health_gateway():
            r=run(["/bin/launchctl","bootout",label])
            if r.returncode:raise ValueError("Watch на паузе; Gateway не удалось остановить.")
    else:
        if not health_gateway():
            if not plist.is_file() or plist.is_symlink():raise ValueError("Gateway ещё не установлен")
            r=run(["/bin/launchctl","kickstart",label])
            if r.returncode:
                r=run(["/bin/launchctl","bootstrap","gui/"+str(uid),str(plist)])
                if r.returncode:raise ValueError("Не удалось запустить Gateway")
        store.set_meta("enabled","1")
    return {"ok":True,"message":"Команда выполнена; проверьте фактическое состояние через Check."}
