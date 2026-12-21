"""Remote Bridge & Remote MCP (JSON-RPC 2.0) for J.A.R.V.I.S. Control.

Allows Claude, ChatGPT (via Remote MCP / HTTPS), and Gemini (via Google Sheets
Apps Script webhook) on mobile devices to dispatch CLI / AI / status tasks to
MacBook Air, MacBook Pro, Office Windows, and Hetzner with destructive-command
approval guard.
"""
from __future__ import annotations

import hmac
import json
import os
import re
import secrets
import socket
import sqlite3
import subprocess
import threading
import uuid
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
TOKEN_FILE = ROOT / ".jarvis-control" / "remote_token.txt"

DANGEROUS_PATTERNS = [
    (re.compile(r"\brm\s+-[^\n]*r[^\n]*f|\brm\s+-[^\n]*f[^\n]*r", re.I), "Рекурсивное удаление (rm -rf)"),
    (re.compile(r"\bsudo\s+rm\b", re.I), "Удаление от имени root (sudo rm)"),
    (re.compile(r"\b(mkfs|dd\s+if=|diskutil\s+erase|format\s+[a-z]:)\b", re.I), "Форматирование/перезапись диска"),
    (re.compile(r"\b(shutdown|reboot|halt|poweroff)\b", re.I), "Перезагрузка/выключение устройства"),
    (re.compile(r"\b(drop\s+table|drop\s+database|truncate\s+table)\b", re.I), "Удаление таблиц/БД"),
    (re.compile(r"\bgit\s+reset\s+--hard\b|\bgit\s+push\s+[^\n]*--force\b", re.I), "Принудительный сброс/пуш Git"),
    (re.compile(r"\bchmod\s+-R\s+777\s+/", re.I), "Массовая смена прав в корне"),
]

VALID_DEVICES = ("auto", "local", "air", "pro", "office", "hetzner")
DEVICE_FILE = ROOT / ".jarvis-control" / "local_device.txt"


def detect_local_device() -> str:
    env_dev = (os.environ.get("JARVIS_DEVICE_ID") or "").strip().lower()
    if env_dev in ("air", "pro", "office", "hetzner"):
        return env_dev
    if DEVICE_FILE.is_file():
        file_dev = DEVICE_FILE.read_text(encoding="utf-8").strip().lower()
        if file_dev in ("air", "pro", "office", "hetzner"):
            return file_dev
    host = socket.gethostname().lower()
    if "pro" in host:
        return "pro"
    return "air"
VALID_MODES = ("shell", "claude", "gemini", "status")


def utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def ensure_token(path: Path = TOKEN_FILE) -> str:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.is_file():
        tok = path.read_text(encoding="utf-8").strip()
        if len(tok) >= 24:
            return tok
    tok = "jrv_" + secrets.token_urlsafe(32)
    path.write_text(tok + "\n", encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return tok


def check_command_safety(command: str) -> str | None:
    for rx, reason in DANGEROUS_PATTERNS:
        if rx.search(command or ""):
            return reason
    return None


class RemoteBridge:
    def __init__(self, db_path: Path, journal, ff_control, devices_mod):
        self.db_path = db_path
        self.journal = journal
        self.ff = ff_control
        self.devices = devices_mod
        self.token = ensure_token()
        self.local_device = detect_local_device()
        with closing(self._connect()) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS remote_tasks (
                    id TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    started_at TEXT,
                    finished_at TEXT,
                    source TEXT NOT NULL,
                    device TEXT NOT NULL,
                    mode TEXT NOT NULL,
                    command TEXT NOT NULL,
                    cwd TEXT,
                    status TEXT NOT NULL,
                    exit_code INTEGER,
                    output TEXT,
                    danger_reason TEXT,
                    approved_by TEXT
                );
                CREATE INDEX IF NOT EXISTS remote_tasks_created ON remote_tasks(created_at DESC);
            """)

    def _connect(self):
        db = sqlite3.connect(self.db_path, timeout=5)
        db.row_factory = sqlite3.Row
        return db

    def verify_token(self, provided: str | None) -> bool:
        if not provided or not isinstance(provided, str):
            return False
        return hmac.compare_digest(provided.strip(), self.token)

    def verify_bearer(self, auth_header: str | None) -> bool:
        if not auth_header or not auth_header.startswith("Bearer "):
            return False
        return self.verify_token(auth_header[7:])

    def info(self) -> dict:
        return {
            "enabled": True,
            "local_device": self.local_device,
            "token_file": str(TOKEN_FILE),
            "token_preview": self.token[:8] + "..." + self.token[-4:],
            "devices": self.devices.inventory(self.ff),
            "endpoints": {
                "mcp": "/mcp",
                "tasks": "/api/remote/tasks",
                "approve": "/api/remote/tasks/<id>/approve",
                "reject": "/api/remote/tasks/<id>/reject",
            },
        }

    def list_tasks(self, limit: int = 25) -> list[dict]:
        limit = max(1, min(int(limit or 25), 100))
        with closing(self._connect()) as db:
            rows = db.execute(
                "SELECT * FROM remote_tasks ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(r) for r in rows]

    def get_task(self, task_id: str) -> dict | None:
        with closing(self._connect()) as db:
            row = db.execute("SELECT * FROM remote_tasks WHERE id=?", (task_id,)).fetchone()
        return dict(row) if row else None

    def _notify(self, title: str, msg: str):
        safe_t = title.replace('"', "'")
        safe_m = msg.replace('"', "'")[:180]
        try:
            subprocess.Popen(
                ["osascript", "-e", f'display notification "{safe_m}" with title "{safe_t}"'],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except OSError:
            pass

    def submit_task(self, data: dict, *, wait: bool = False) -> dict:
        if not isinstance(data, dict):
            raise ValueError("Ожидается JSON-объект задачи")
        device = str(data.get("device") or self.local_device).strip().lower()
        if device not in VALID_DEVICES:
            raise ValueError(f"Неизвестное устройство: {device}. Доступны: {', '.join(VALID_DEVICES)}")
        if device in ("auto", "local"):
            device = self.local_device
        mode = str(data.get("mode") or "shell").strip().lower()
        if mode not in VALID_MODES:
            raise ValueError(f"Неизвестный режим: {mode}. Доступны: {', '.join(VALID_MODES)}")
        command = str(data.get("command") or "").strip()
        if mode != "status" and not command:
            raise ValueError("Укажите текст команды или промпта в поле command")
        if len(command) > 8000:
            raise ValueError("Команда слишком длинная (максимум 8000 символов)")
        source = str(data.get("source") or "Remote").strip()[:60]
        cwd = str(data.get("cwd") or "").strip() or str(ROOT)
        task_id = "rt-" + uuid.uuid4().hex[:10]
        now = utc()

        danger = check_command_safety(command) if mode == "shell" else None
        status = "needs_approval" if danger else "queued"

        with closing(self._connect()) as db, db:
            db.execute(
                """INSERT INTO remote_tasks
                   (id, created_at, source, device, mode, command, cwd, status, danger_reason)
                   VALUES (?,?,?,?,?,?,?,?,?)""",
                (task_id, now, source, device, mode, command or "status", cwd, status, danger),
            )

        if danger:
            self._notify("J.A.R.V.I.S. · Требуется подтверждение", f"[{device}] {danger}: {command[:80]}")
            return self.get_task(task_id)

        if wait:
            self._run_task(task_id)
            return self.get_task(task_id)

        threading.Thread(target=self._run_task, args=(task_id,), daemon=True).start()
        return self.get_task(task_id)

    def approve_task(self, task_id: str, approver: str = "owner") -> dict:
        task = self.get_task(task_id)
        if not task:
            raise ValueError("Задача не найдена")
        if task["status"] != "needs_approval":
            raise ValueError(f"Задача в статусе {task['status']}, подтверждение не требуется")
        with closing(self._connect()) as db, db:
            db.execute(
                "UPDATE remote_tasks SET status='queued', approved_by=? WHERE id=?",
                (approver, task_id),
            )
        threading.Thread(target=self._run_task, args=(task_id,), daemon=True).start()
        return self.get_task(task_id)

    def reject_task(self, task_id: str) -> dict:
        task = self.get_task(task_id)
        if not task:
            raise ValueError("Задача не найдена")
        with closing(self._connect()) as db, db:
            db.execute(
                "UPDATE remote_tasks SET status='rejected', finished_at=?, output='Отклонено владельцем' WHERE id=?",
                (utc(), task_id),
            )
        return self.get_task(task_id)

    def _run_task(self, task_id: str):
        task = self.get_task(task_id)
        if not task:
            return
        started = utc()
        with closing(self._connect()) as db, db:
            db.execute("UPDATE remote_tasks SET status='running', started_at=? WHERE id=?", (started, task_id))

        run_id = f"remote-{task_id}"
        try:
            self.journal.emit({
                "run": run_id,
                "kind": "run_started",
                "agent": "it",
                "source": task["source"],
                "project": "p10-jarvis-control",
                "message": f"[{task['device']}:{task['mode']}] {task['command'][:120]}",
            })
        except Exception:
            pass

        exit_code = 0
        output = ""
        final_status = "done"
        try:
            device = task["device"]
            mode = task["mode"]
            command = task["command"]
            cwd = task["cwd"] or str(ROOT)

            if mode == "status":
                inv = self.devices.inventory(self.ff)
                output = json.dumps({"devices": inv, "time": utc()}, ensure_ascii=False, indent=2)
            elif device == self.local_device:
                env = os.environ.copy()
                env["PATH"] = "/opt/homebrew/bin:/usr/local/bin:" + env.get("PATH", "")
                if mode == "shell":
                    proc = subprocess.run(
                        ["/bin/bash", "-lc", command],
                        cwd=cwd if Path(cwd).is_dir() else str(ROOT),
                        env=env,
                        capture_output=True,
                        text=True,
                        timeout=120,
                    )
                elif mode == "claude":
                    proc = subprocess.run(
                        ["/opt/homebrew/bin/claude", "-p", command],
                        cwd=cwd if Path(cwd).is_dir() else str(ROOT),
                        env=env,
                        capture_output=True,
                        text=True,
                        timeout=180,
                    )
                elif mode == "gemini":
                    proc = subprocess.run(
                        ["/opt/homebrew/bin/gemini", "-p", command],
                        cwd=cwd if Path(cwd).is_dir() else str(ROOT),
                        env=env,
                        capture_output=True,
                        text=True,
                        timeout=180,
                    )
                else:
                    raise ValueError(f"Неподдерживаемый режим: {mode}")
                exit_code = proc.returncode
                combined = (proc.stdout or "") + (("\n[stderr]\n" + proc.stderr) if proc.stderr else "")
                output = combined.strip()[:16000] or "(пустой вывод)"
                if exit_code != 0:
                    final_status = "failed"
            else:
                alias = self.devices.config().get(device)
                if not alias or not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,79}", alias):
                    raise RuntimeError(
                        f"Устройство '{device}' не настроено в .jarvis-control/devices.json (нужен SSH-псевдоним)"
                    )
                remote_cmd = command
                if mode == "claude":
                    remote_cmd = f"claude -p {json.dumps(command)}"
                elif mode == "gemini":
                    remote_cmd = f"gemini -p {json.dumps(command)}"
                ssh_cmd = [
                    "/usr/bin/ssh",
                    "-oBatchMode=yes",
                    "-oStrictHostKeyChecking=yes",
                    "-oConnectTimeout=6",
                    "-oClearAllForwardings=yes",
                    "-oForwardAgent=no",
                    alias,
                    remote_cmd,
                ]
                proc = subprocess.run(ssh_cmd, capture_output=True, text=True, timeout=120)
                exit_code = proc.returncode
                combined = (proc.stdout or "") + (("\n[stderr]\n" + proc.stderr) if proc.stderr else "")
                output = combined.strip()[:16000] or "(пустой вывод)"
                if exit_code != 0:
                    final_status = "failed"
        except subprocess.TimeoutExpired:
            exit_code = 124
            final_status = "failed"
            output = "Таймаут выполнения команды"
        except Exception as exc:
            exit_code = 1
            final_status = "failed"
            output = f"Ошибка: {exc}"

        finished = utc()
        with closing(self._connect()) as db, db:
            db.execute(
                "UPDATE remote_tasks SET status=?, finished_at=?, exit_code=?, output=? WHERE id=?",
                (final_status, finished, exit_code, output, task_id),
            )

        try:
            self.journal.emit({
                "run": run_id,
                "kind": "run_finished" if final_status == "done" else "run_failed",
                "agent": "it",
                "source": task["source"],
                "message": f"[{task['device']}] {final_status} (code={exit_code})",
                "payload": f"Команда: {task['command']}\n\nВывод:\n{output[:4000]}",
                "verification": f"exit_code={exit_code} на {task['device']}",
            })
        except Exception:
            pass

    def handle_mcp(self, payload: dict) -> dict | None:
        """Full JSON-RPC 2.0 MCP Streamable HTTP handler for Gemini / Claude / ChatGPT."""
        req_id = payload.get("id")
        method = payload.get("method", "")
        params = payload.get("params") or {}

        # JSON-RPC notifications (no id) must return HTTP 202 Accepted with empty body
        if method.startswith("notifications/") or ("id" not in payload and method):
            return None

        if method == "initialize":
            client_ver = params.get("protocolVersion") if isinstance(params, dict) else None
            proto = client_ver if isinstance(client_ver, str) and client_ver.startswith("202") else "2025-03-26"
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": proto,
                    "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": {"name": f"jarvis-control-{self.local_device}", "version": "1.2.0"},
                },
            }
        if method == "ping":
            return {"jsonrpc": "2.0", "id": req_id, "result": {}}
        if method == "resources/list":
            return {"jsonrpc": "2.0", "id": req_id, "result": {"resources": []}}
        if method == "prompts/list":
            return {"jsonrpc": "2.0", "id": req_id, "result": {"prompts": []}}
        if method == "tools/list":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "tools": [
                        {
                            "name": "jarvis_list_devices",
                            "description": "Показать список устройств J.A.R.V.I.S. (air, pro, office, hetzner) и их онлайн-статус.",
                            "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
                        },
                        {
                            "name": "jarvis_run_task",
                            "description": "Выполнить команду или задачу на выбранном устройстве (air, pro, office, hetzner). Опасные команды (удаление/сброс) ставятся на подтверждение владельца.",
                            "inputSchema": {
                                "type": "object",
                                "properties": {
                                    "device": {"type": "string", "enum": ["air", "pro", "office", "hetzner", "auto"]},
                                    "mode": {"type": "string", "enum": ["shell", "claude", "gemini", "status"]},
                                    "command": {"type": "string"},
                                    "cwd": {"type": "string"},
                                    "source": {"type": "string"},
                                },
                                "required": ["device", "command"],
                            },
                        },
                        {
                            "name": "jarvis_get_task",
                            "description": "Получить статус и вывод удалённой задачи по её ID.",
                            "inputSchema": {
                                "type": "object",
                                "properties": {"id": {"type": "string"}},
                                "required": ["id"],
                            },
                        },
                        {
                            "name": "jarvis_list_tasks",
                            "description": "Показать последние задачи, запущенные с телефона или удалённо.",
                            "inputSchema": {
                                "type": "object",
                                "properties": {"limit": {"type": "integer"}},
                            },
                        },
                    ]
                },
            }
        if method == "tools/call":
            name = params.get("name")
            args = params.get("arguments") or {}
            try:
                if name == "jarvis_list_devices":
                    res = self.devices.inventory(self.ff)
                elif name == "jarvis_run_task":
                    args.setdefault("source", "Remote-MCP")
                    res = self.submit_task(args, wait=True)
                elif name == "jarvis_get_task":
                    res = self.get_task(str(args.get("id") or "")) or {"error": "Задача не найдена"}
                elif name == "jarvis_list_tasks":
                    res = self.list_tasks(int(args.get("limit") or 15))
                else:
                    return {
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "error": {"code": -32601, "message": f"Unknown tool: {name}"},
                    }
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [{"type": "text", "text": json.dumps(res, ensure_ascii=False, indent=2)}]
                    },
                }
            except Exception as exc:
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "isError": True,
                        "content": [{"type": "text", "text": f"Ошибка: {exc}"}],
                    },
                }
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"},
        }
