"""Publish J.A.R.V.I.S. events from another authorized executor (HTTP or direct local SQLite)."""
import argparse
import json
import sys
from pathlib import Path
from urllib.request import Request, urlopen

BASE = "http://127.0.0.1:8765"
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--direct", action="store_true",
                    help="Read/write local SQLite directly without HTTP network calls")
parser.add_argument("--state", type=Path, default=ROOT / ".jarvis-control" / "state.sqlite",
                    help="Path to local state.sqlite when using --direct")
commands = parser.add_subparsers(dest="command", required=True)
commands.add_parser("plan", help="Read approved/saved workflow and role overrides")
commands.add_parser("preflight", help="Check active recurring failure warnings and System Health Score")
commands.add_parser("skills", help="Sync and list local .agents/skills versions")
prune_cmd = commands.add_parser("prune", help="Delete old closed runs from local SQLite journal")
prune_cmd.add_argument("--days", type=int, default=30)
prune_cmd.add_argument("--keep", type=int, default=200)
event = commands.add_parser("event", help="Record an actual runtime event")
event.add_argument("run")
event.add_argument("kind")
event.add_argument("message")
event.add_argument("--agent")
event.add_argument("--target")
event.add_argument("--resource")
event.add_argument("--project")
event.add_argument("--source", help="Executor name, e.g. Gemini or ChatGPT")
event.add_argument("--payload", help="Full text passed between agents (e.g. handoff brief)")
event.add_argument("--payload-file", help="Read payload text from file path or '-' for stdin")
event.add_argument("--input-tokens", type=int)
event.add_argument("--output-tokens", type=int)
event.add_argument("--cached-input-tokens", type=int)
event.add_argument("--cost-usd", type=float)
event.add_argument("--model", help="Model name for local cost estimation, e.g. gemini-2.5-pro")
event.add_argument("--no-auto-cost", action="store_true", help="Disable automatic token/cost fallback estimation")
event.add_argument("--verification", help="Фактический способ проверки результата")
args = parser.parse_args()


def load_payload():
    if getattr(args, "payload_file", None):
        if args.payload_file == "-":
            return sys.stdin.read()
        return Path(args.payload_file).read_text(encoding="utf-8")
    return getattr(args, "payload", None)


if args.direct:
    sys.path.insert(0, str(HERE))
    from server import Journal  # noqa: E402
    journal = Journal(args.state, Path.home() / ".jarvis-telegram")
    if args.command == "plan":
        work = journal.workflow()
        profiles = journal.profiles()
        result = {key: work[key] for key in ("id", "title", "revision", "nodes", "edges")}
        result["profiles"] = [
            {key: profile[key] for key in ("id", "enabled", "instructions")}
            for profile in profiles
        ]
    elif args.command == "preflight":
        result = journal.snapshot()["health"]
    elif args.command == "skills":
        result = {"skills": journal.skill_registry()}
    elif args.command == "prune":
        result = journal.prune_runs(days=args.days, keep=args.keep)
    else:
        fields = vars(args).copy()
        for key in ("command", "direct", "state", "payload_file"):
            fields.pop(key, None)
        payload_text = load_payload()
        if payload_text is not None:
            fields["payload"] = payload_text
        usage = {key: fields.pop(key) for key in ("input_tokens", "output_tokens", "cached_input_tokens", "cost_usd", "model")}
        payload = {key: value for key, value in fields.items() if value is not None and value is not False}
        usage = {key: value for key, value in usage.items() if value is not None}
        if usage:
            payload["usage"] = usage
        report = journal.emit(payload)
        result = {"ok": True, **({"review": report} if report else {})}
else:
    if args.command == "plan":
        with urlopen(BASE + "/api/workflows/coffee-17", timeout=5) as response:
            work = json.load(response)
        with urlopen(BASE + "/api/state", timeout=5) as response:
            profiles = json.load(response)["profiles"]
        result = {key: work[key] for key in ("id", "title", "revision", "nodes", "edges")}
        result["profiles"] = [
            {key: profile[key] for key in ("id", "enabled", "instructions")}
            for profile in profiles
        ]
    elif args.command == "preflight":
        with urlopen(BASE + "/api/health", timeout=5) as response:
            result = json.load(response)
    elif args.command == "skills":
        with urlopen(BASE + "/api/skills/versions", timeout=5) as response:
            result = json.load(response)
    elif args.command == "prune":
        request = Request(BASE + "/api/retention", json.dumps({"days": args.days, "keep": args.keep}).encode(),
                          {"Content-Type": "application/json"}, method="POST")
        with urlopen(request, timeout=5) as response:
            result = json.load(response)
    else:
        fields = vars(args).copy()
        for key in ("command", "direct", "state", "payload_file"):
            fields.pop(key, None)
        payload_text = load_payload()
        if payload_text is not None:
            fields["payload"] = payload_text
        usage = {key: fields.pop(key) for key in ("input_tokens", "output_tokens", "cached_input_tokens", "cost_usd", "model")}
        payload = {key: value for key, value in fields.items() if value is not None and value is not False}
        usage = {key: value for key, value in usage.items() if value is not None}
        if usage:
            payload["usage"] = usage
        request = Request(BASE + "/api/events", json.dumps(payload, ensure_ascii=False).encode(),
                          {"Content-Type": "application/json"}, method="POST")
        with urlopen(request, timeout=5) as response:
            result = json.load(response)

print(json.dumps(result, ensure_ascii=False))
