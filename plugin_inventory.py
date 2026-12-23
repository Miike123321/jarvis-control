"""Local plugin names/status inventory. Never return commands, URLs, env values or auth tokens."""
from pathlib import Path
import re,json,time,threading
from setup_status import find_cli,run_auth
try:import tomllib
except ImportError:tomllib=None
LOCK=threading.Lock();CACHE=[];CHECKED=0.;RUNNING=False
NAME=re.compile(r"^[\w .@+()\-/·]{1,100}$",re.UNICODE)
def label(v,fallback):
 return v if isinstance(v,str) and NAME.fullmatch(v) else fallback
def codex_plugins(home):
 h=home/".codex";cfg={}
 try:
  if tomllib:cfg=tomllib.loads((h/"config.toml").read_text())
 except (OSError,ValueError):pass
 configured=cfg.get("plugins",{});out={}
 cache=h/"plugins/cache"
 if cache.is_dir():
  for market in sorted(cache.iterdir())[:30]:
   if not market.is_dir() or market.is_symlink():continue
   for pkg in sorted(market.iterdir())[:150]:
    if not pkg.is_dir() or pkg.is_symlink():continue
    key=pkg.name+"@"+market.name;name=label(pkg.name,"Plugin")
    for manifest in sorted(pkg.glob("*/.codex-plugin/plugin.json"),reverse=True)[:3]:
     try:
      if manifest.stat().st_size>1000000:continue
      d=json.loads(manifest.read_text());name=label(d.get("interface",{}).get("displayName"),name);break
     except (OSError,ValueError,TypeError):continue
    c=configured.get(key);state="enabled" if isinstance(c,dict) and c.get("enabled") is True else "disabled" if isinstance(c,dict) and c.get("enabled") is False else "cached"
    out[key]={"name":name,"kind":"plugin","state":state}
 for key,c in configured.items():
  if key not in out and isinstance(key,str) and isinstance(c,dict):
   out[key]={"name":label(key.split("@")[0],"Plugin"),"kind":"plugin","state":"enabled" if c.get("enabled") is True else "disabled" if c.get("enabled") is False else "configured"}
 return sorted(out.values(),key=lambda x:(x["state"]!="enabled",x["name"].casefold()))[:200]
def mcp_codex():
 cli=find_cli("codex");r=run_auth([cli,"mcp","list","--json"]) if cli else None
 try:
  if r.returncode:raise ValueError()
  data=json.loads(r.stdout)
  return [{"name":label(x.get("name"),"MCP"),"kind":"MCP","state":"configured" if x.get("enabled") is True else "disabled"} for x in data if isinstance(x,dict)][:100],True
 except (AttributeError,TypeError,ValueError):return [],False
def mcp_gemini():
 cli=find_cli("agy");r=run_auth([cli,"mcp","list"]) if cli else None
 if not r or r.returncode:return [],"Не удалось прочитать MCP-конфигурацию"
 text=(r.stdout+" "+r.stderr).strip()
 if "No MCP servers configured" in text:return [],"CLI подтвердил: MCP-серверы не настроены."
 # Extract only clearly labelled server names, not URLs/arguments or other output.
 out=[]
 for line in text.splitlines()[:150]:
  m=re.fullmatch(r"\s*([A-Za-z0-9_.-]{1,80})\s+\((enabled|disabled)\)\s*",line,re.I)
  if m:out.append({"name":m[1],"kind":"MCP","state":"configured" if m[2].lower()=="enabled" else "disabled"})
 return out,("Список конфигурации; доступность отдельно проверяется." if out else "Формат списка не распознан; не считаю серверы подключёнными.")
def local_catalog(root):
 root=Path(root)
 skills=[]
 try:
  for p in sorted((root.parent/".agents/skills").iterdir()):
   if p.is_dir() and not p.is_symlink() and (p/"SKILL.md").is_file():skills.append({"name":label(p.name,"Skill"),"kind":"skill","state":"present"})
 except OSError:pass
 modules=[]
 for p in sorted(Path(__file__).parent.glob("*.py")):
  if not p.name.startswith("test_") and p.name not in ("sync_github_public.py","server.py") and not p.is_symlink():modules.append({"name":label(p.stem,"Module"),"kind":"module","state":"present"})
 return [{"provider":"jarvis-skills","label":"JARVIS · локальные навыки","items":skills,"note":"Присутствие навыка не означает, что каждый подписочный CLI вызов его использует."},{"provider":"jarvis-modules","label":"JARVIS · программные модули","items":modules,"note":"Инвентарь исходных компонентов; состояние исполняемых сервисов — на живой карте."}]
def refresh(home):
 global CACHE,CHECKED,RUNNING
 try:
  plugins=codex_plugins(home);mcp,ok=mcp_codex();g,note=mcp_gemini()
  with LOCK:
   CACHE=[{"provider":"chatgpt","label":"ChatGPT / Codex · плагины","items":plugins,"note":"Локальная конфигурация и кэш каталога. Cached не означает активное подключение. Текстовые задания Gateway изолированы и не используют плагины автоматически."},{"provider":"codex-mcp","label":"Codex · MCP","items":mcp,"note":"Настроенные серверы, не проверка фактической доступности." if ok else "Конфигурация не прочитана."},{"provider":"gemini","label":"Gemini / Antigravity · MCP","items":g,"note":note+" Подписочный текстовый маршрут Gateway не запускает MCP."}];CHECKED=time.time()
 finally:
  with LOCK:RUNNING=False
def snapshot(root,home=None):
 global RUNNING
 with LOCK:
  if not RUNNING and (not CHECKED or time.time()-CHECKED>300):
   RUNNING=True;threading.Thread(target=refresh,args=(home or Path.home(),),daemon=True,name="jarvis-plugin-list").start()
  current=list(CACHE)
 if not current:current=[{"provider":"chatgpt","label":"ChatGPT / Codex","items":[],"note":"Проверяю локальный каталог…"},{"provider":"gemini","label":"Gemini / Antigravity","items":[],"note":"Проверяю MCP-конфигурацию…"}]
 return current+local_catalog(root)
