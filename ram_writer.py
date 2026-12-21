from __future__ import annotations
"""Scoped, append-only Obsidian RAM writer. No arbitrary paths or telemetry payloads."""
import argparse
import fcntl
import hashlib
import json
import os
import re
import stat
import tempfile
from datetime import datetime
from pathlib import Path

RAM = Path(__file__).resolve().parent.parent / "Obsidian-RAM"
ID = re.compile(r"[A-Za-z0-9_-]{1,100}\Z")
PROJECT = re.compile(r"P[0-9]+_[A-Za-z0-9_-]+\.md\Z")
LIMIT = 12000

def _target(root, relative):
    path = root / relative
    if path.is_symlink() or path.parent.is_symlink() or not path.is_file():
        raise ValueError("RAM: разрешены только существующие обычные заметки")
    if not path.resolve().is_relative_to(root.resolve()):
        raise ValueError("RAM: путь вне хранилища")
    return path

def _atomic(path, text):
    mode = stat.S_IMODE(path.stat().st_mode)
    fd, name = tempfile.mkstemp(prefix=".ram-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as fh:
            os.fchmod(fh.fileno(), mode)
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(name, path)
        with path.open("rb") as fh:
            actual = fh.read()
        if actual != text.encode("utf-8"):
            raise OSError("RAM: проверка записи не пройдена")
        return hashlib.sha256(actual).hexdigest()
    finally:
        if os.path.exists(name):
            os.unlink(name)

def save(run_id, summary, project=None, *, root=RAM, kind="context"):
    if not isinstance(run_id, str) or not ID.fullmatch(run_id):
        raise ValueError("RAM: некорректный идентификатор")
    if not isinstance(summary, str) or not summary.strip() or len(summary) > LIMIT:
        raise ValueError("RAM: требуется текст 1–12000 символов")
    if "<!-- jarvis-ram:" in summary:
        raise ValueError("RAM: зарезервированный маркер")
    if kind not in ("context", "handoff"):
        raise ValueError("RAM: неизвестный тип записи")
    root = Path(root)
    targets = [_target(root, "01_Active_Sessions/LATEST.md")]
    if project is not None:
        if not isinstance(project, str) or not PROJECT.fullmatch(project):
            raise ValueError("RAM: укажите точное имя существующей карточки P<N>_*.md")
        targets.append(_target(root, "02_Projects/" + project))
    marker = f"<!-- jarvis-ram:{kind}:{run_id} -->"
    digest = hashlib.sha256(summary.strip().encode()).hexdigest()
    entry = f"\n{marker}\n<!-- sha256:{digest} -->\n## {datetime.now().astimezone().isoformat(timespec='seconds')} · {kind} · {run_id}\n\n{summary.strip()}\n\n"
    results = []
    lock_path = root / ".jarvis-ram.lock"
    with os.fdopen(os.open(lock_path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600), "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        pending = []
        for path in targets:
            before = path.read_bytes().decode("utf-8")
            if marker in before:
                if marker + f"\n<!-- sha256:{digest} -->" not in before:
                    raise ValueError("RAM: этот ID уже сохранён с другим текстом; используйте новый ID")
                results.append({"note": path.name, "status": "already_saved", "sha256": hashlib.sha256(before.encode()).hexdigest()})
                continue
            # Preserve entire previous document; new hot context is placed after YAML so context_slice sees it first.
            pos = 0
            if before.startswith("---\n"):
                end = before.find("\n---\n", 4)
                if end >= 0:
                    pos = end + 5
            if path.name != "LATEST.md":
                pos = len(before)
            after = before[:pos] + entry + before[pos:]
            pending.append((path, before, after))
        for path, before, after in pending:
            if path.read_bytes() != before.encode("utf-8"):
                raise OSError("RAM: заметка изменилась параллельно; повторите сохранение")
            results.append({"note": path.name, "status": "saved", "sha256": _atomic(path, after)})
    return {"ok": True, "run": run_id, "notes": results}

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("run_id")
    p.add_argument("--summary", required=True, help="Краткий контекст без секретов; не полный диалог")
    p.add_argument("--project", help="Точное имя существующей карточки")
    a = p.parse_args()
    try:
        print(json.dumps(save(a.run_id, a.summary, a.project), ensure_ascii=False))
    except (OSError, ValueError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 1
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
