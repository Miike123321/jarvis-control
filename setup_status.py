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

def snapshot(*, locate=find_cli, runner=run_auth, version=sys.version_info):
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
    return {"backendAvailable":True,"backendHealth":{"status":"ok","checkedAt":datetime.now(timezone.utc).isoformat()},"steps":steps}
