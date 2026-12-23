"""Bounded command construction/parser for official subscription CLI jobs.
Not a generic proxy: caller must approve an isolated workspace, prompt and provider route.
"""
from dataclasses import dataclass
from pathlib import Path
import json,os,re,subprocess,signal
@dataclass(frozen=True)
class JobSpec:
    provider:str
    workdir:Path
    prompt:str
    write_files:tuple[str,...]=()
    timeout:int=180
    effort:str|None=None

def build_command(job:JobSpec,approved_root:Path,cli:str):
    approved=approved_root.resolve(strict=True);cwd=job.workdir.resolve(strict=True)
    if not cwd.is_dir() or not cwd.is_relative_to(approved) or cwd==approved:
        raise ValueError("job must use a separate approved workspace")
    if not isinstance(job.prompt,str) or not 0<len(job.prompt)<=12000 or not 1<=job.timeout<=600:
        raise ValueError("bounded prompt and timeout required")
    allowed=[]
    for name in job.write_files:
        if not isinstance(name,str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,150}",name) or name in (".",".."):
            raise ValueError("only exact workspace filenames")
        p=cwd/name
        if p.is_symlink() or not p.resolve().is_relative_to(cwd):raise ValueError("unsafe write path")
        allowed.append(str(p))
    if job.effort not in (None,"low","medium","high"):raise ValueError("unsupported reasoning effort")
    if job.provider=="codex":
        # Codex workspace-write protects the working root but is not an exact-file permission.
        # Caller must verify all changed files against allowlist before acceptance.
        args=[cli,"exec","--skip-git-repo-check","--sandbox","workspace-write" if allowed else "read-only","--json"]
        if not allowed:
            # Text-only prompts must not reach connected apps or shell even via Code Mode.
            # Ignore user config for this isolated invocation; retain official local authentication.
            args+=["--ignore-user-config","--disable","shell_tool","--disable","apps","--disable","code_mode_host","--disable","code_mode","--disable","incremental_exec_tools","--disable","incremental_tools","--disable","incremental_tools_legacy","--disable","plugins","--disable","hooks","--no-subagents","--no-read-memories","--web-search","disabled","--ephemeral"]
        if job.effort:args+=["--effort",job.effort]
        args+=[job.prompt]
    elif job.provider=="gemini":
        args=[cli,"--sandbox","--mode","accept-edits" if allowed else "plan","--output-format","json","--print-timeout",str(job.timeout)+"s"]
        if allowed:args+=["--settings",json.dumps({"permissions":{"allow":["write_file("+p+")" for p in allowed]}})]
        else:
            args+=["--no-server","--settings",json.dumps({"modelProvider":"","permissions":{"deny":["read_file(*)","write_file(*)","command(*)","unsandboxed(*)","read_url(*)","execute_url(*)","download_url(*)","mcp(*)"]}})]
        if job.effort:args+=["--effort",job.effort]
        args+=["-p",job.prompt]
    else:raise ValueError("unsupported official CLI")
    return args,cwd,tuple(allowed)

def clean_env(environ=None):
    env=dict(os.environ if environ is None else environ)
    for name in ("OPENAI_API_KEY","GEMINI_API_KEY","GOOGLE_API_KEY","ANTHROPIC_API_KEY"):env.pop(name,None)
    return env

def parse_gemini(exit_code,stdout):
    try:r=json.loads(stdout)
    except (ValueError,TypeError):return {"status":"blocked","reason":"invalid_json"}
    if exit_code or r.get("status")!="SUCCESS" or r.get("denied_actions") or not r.get("response"):
        return {"status":"blocked","reason":"provider_error_or_permission_denied"}
    usage=r.get("usage",{})
    return {"status":"response_ready","response":r["response"],"usage":{k:v for k,v in usage.items() if k in {"input_tokens","output_tokens","total_tokens","thinking_tokens","cache_read_tokens"} and isinstance(v,int)}}

def parse_codex(exit_code,stdout):
    response=[];completed=False;failed=False;usage={}
    for line in stdout.splitlines():
        try:e=json.loads(line)
        except ValueError:continue
        kind=e.get("type")
        if kind in ("turn.failed","error"):failed=True
        elif kind=="turn.completed":completed=True;usage=e.get("usage",{})
        elif kind=="item.completed":
            item=e.get("item",{})
            if item.get("type")=="agent_message":response.append(str(item.get("text","")))
    if exit_code or failed or not completed or not response:return {"status":"blocked","reason":"incomplete_or_failed"}
    return {"status":"response_ready","response":"\n".join(response),"usage":{k:v for k,v in usage.items() if isinstance(v,int) and k in {"input_tokens","output_tokens","cached_input_tokens"}}}

def run_staged_job(job,approved_root,cli,*,subscription_verified=False,popen=subprocess.Popen):
    """For trusted personal coding tasks only, not externally supplied prompt proxy.
    Caller verifies subscription entitlement, allowed workspace/data, quotas, and results.
    No raw stdout/stderr is logged; success still needs test/review and file diff.
    """
    if not subscription_verified:return {"status":"blocked","reason":"subscription_not_verified"}
    args,cwd,_=build_command(job,approved_root,cli)
    if popen is not subprocess.Popen:
        return _execute(job,args,cwd,popen)
    # Every real built-in CLI caller shares the same per-provider lease.
    from model_execution import Lease
    from project_intake_runner import provider_verified
    runtime=Path(__file__).resolve().parent.parent/".jarvis-control"
    try:
        with Lease(runtime,job.provider) as lease:
            fresh=provider_verified(job.provider)
            if not fresh or Path(fresh).resolve()!=Path(cli).resolve():return {"status":"blocked","reason":"subscription_reserve_or_auth_unverified"}
            lease.start()
            result=_execute(job,args,cwd,popen,pass_fds=(lease.fd,))
            lease.finish(result)
            return result
    except BlockingIOError:return {"status":"blocked","reason":"provider_busy_no_automatic_retry"}
    except (OSError,ValueError):return {"status":"blocked","reason":"shared_execution_guard_unavailable"}

def _execute(job,args,cwd,popen,**kwargs):
    try:
        process=popen(args,cwd=cwd,env=clean_env(),stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,start_new_session=True,**kwargs)
    except OSError:return {"status":"blocked","reason":"cli_unavailable"}
    try:
        stdout,stderr=process.communicate(timeout=job.timeout)
    except subprocess.TimeoutExpired:
        try:os.killpg(process.pid,signal.SIGTERM)
        except ProcessLookupError:pass
        try:process.communicate(timeout=3)
        except subprocess.TimeoutExpired:
            try:os.killpg(process.pid,signal.SIGKILL)
            except ProcessLookupError:pass
            process.communicate()
        return {"status":"blocked","reason":"timeout_no_automatic_retry"}
    if len(stdout)>8_000_000:return {"status":"blocked","reason":"oversized_response"}
    if job.provider=="gemini" and ("auto-denied" in stderr or "no output produced" in stderr):
        return {"status":"blocked","reason":"permission_denied"}
    if not job.write_files and job.provider=="codex":
        for line in stdout.splitlines():
            try:event=json.loads(line)
            except ValueError:continue
            if event.get("type") in ("item.started","item.completed"):
                kind=event.get("item",{}).get("type")
                if kind not in (None,"agent_message","reasoning","error"):
                    return {"status":"blocked","reason":"unexpected_tool_attempt"}
    return parse_gemini(process.returncode,stdout) if job.provider=="gemini" else parse_codex(process.returncode,stdout)
