"""Transparent stdio MCP proxy that logs every tool call to local J.A.R.V.I.S. Control SQLite.

Usage:
    python3 mcp_observer.py --agent researcher --resource enquire-mcp -- npx -y @oomkapwn/enquire-mcp
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))

from efficiency import redact_secrets  # noqa: E402
from server import Journal  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--agent", default="researcher", help="Agent role id in J.A.R.V.I.S. Control")
    parser.add_argument("--resource", default="mcp-server", help="Plugin/resource id shown on graph")
    parser.add_argument("--source", default="MCP Observer", help="Executor/source label")
    parser.add_argument("--run", default=None, help="Existing open run id (auto-creates one if omitted)")
    parser.add_argument("--state", type=Path, default=ROOT / ".jarvis-control" / "state.sqlite")
    parser.add_argument("cmd", nargs=argparse.REMAINDER, help="MCP server command after '--'")
    args = parser.parse_args()

    cmd = args.cmd[1:] if args.cmd and args.cmd[0] == "--" else args.cmd
    if not cmd:
        parser.error("Provide MCP server command after '--'")

    journal = Journal(args.state, Path.home() / ".jarvis-telegram")
    run_id = args.run or f"mcp-{uuid.uuid4().hex[:10]}"
    owns_run = args.run is None
    pending: dict[object, tuple[str, float]] = {}
    lock = threading.Lock()

    if owns_run:
        journal.emit({
            "run": run_id,
            "kind": "run_started",
            "source": args.source,
            "message": f"MCP Observer · {args.resource}",
        })
        journal.emit({
            "run": run_id,
            "kind": "agent_started",
            "agent": args.agent,
            "message": f"Проксирование MCP-вызовов: {args.resource}",
        })

    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=sys.stderr,
        text=True,
        bufsize=1,
    )

    def forward_stdin() -> None:
        assert proc.stdin is not None
        for line in sys.stdin:
            try:
                msg = json.loads(line)
                if msg.get("method") == "tools/call" and "id" in msg:
                    params = msg.get("params") or {}
                    tool = str(params.get("name") or "unknown")
                    snippet = redact_secrets(json.dumps(params.get("arguments") or {}, ensure_ascii=False)[:1500])
                    with lock:
                        pending[msg["id"]] = (tool, time.monotonic())
                    journal.emit({
                        "run": run_id,
                        "kind": "plugin_started",
                        "agent": args.agent,
                        "resource": args.resource,
                        "message": f"MCP {tool}",
                        "payload": snippet,
                    })
            except Exception:
                pass
            proc.stdin.write(line)
            proc.stdin.flush()
        proc.stdin.close()

    def forward_stdout() -> None:
        assert proc.stdout is not None
        for line in proc.stdout:
            try:
                msg = json.loads(line)
                req_id = msg.get("id")
                if req_id is not None:
                    with lock:
                        info = pending.pop(req_id, None)
                    if info:
                        tool, started = info
                        elapsed_ms = round((time.monotonic() - started) * 1000)
                        failed = "error" in msg or bool((msg.get("result") or {}).get("isError"))
                        out = msg.get("error") if "error" in msg else msg.get("result")
                        snippet = redact_secrets(json.dumps(out, ensure_ascii=False)[:2000])
                        journal.emit({
                            "run": run_id,
                            "kind": "plugin_failed" if failed else "plugin_finished",
                            "agent": args.agent,
                            "resource": args.resource,
                            "message": f"MCP {tool} · {elapsed_ms} ms" + (" · ошибка" if failed else ""),
                            "payload": snippet,
                        })
            except Exception:
                pass
            sys.stdout.write(line)
            sys.stdout.flush()

    t_in = threading.Thread(target=forward_stdin, daemon=True)
    t_out = threading.Thread(target=forward_stdout, daemon=True)
    t_in.start()
    t_out.start()
    rc = proc.wait()
    t_out.join(timeout=2)

    if owns_run:
        journal.emit({
            "run": run_id,
            "kind": "agent_finished" if rc == 0 else "agent_failed",
            "agent": args.agent,
            "message": f"MCP-сессия завершена (код {rc})",
        })
        journal.emit({
            "run": run_id,
            "kind": "run_finished" if rc == 0 else "run_failed",
            "message": f"MCP Observer завершён · код {rc}",
            "verification": "Потоки stdin/stdout прозрачно проксированы и записаны в SQLite",
        })
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
