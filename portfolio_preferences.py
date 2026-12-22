"""Local portfolio preferences, independent of the canonical registry."""
import json
import os
import re
import tempfile
from datetime import date
import threading
from pathlib import Path

PATH = Path(__file__).resolve().parent.parent / ".jarvis-control" / "portfolio-preferences.json"
LOCK = threading.Lock()


def read():
    try:
        return json.loads(PATH.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"projects": {}, "order": [], "mode": "priority"}


def save(data):
    if not isinstance(data, dict) or not isinstance(data.get("projects"), dict):
        raise ValueError("Некорректные настройки")
    projects = {}
    for ident, entry in data["projects"].items():
        if not re.fullmatch(r"\d{1,4}", ident) or not isinstance(entry, dict):
            raise ValueError("Некорректный проект")
        priority = entry.get("priority", "")
        pin = entry.get("pin", "none")
        if priority not in ("", "high", "medium", "low") or pin not in ("none", "top", "bottom"):
            raise ValueError("Некорректный приоритет")
        projects[ident] = {"priority": priority, "pin": pin}
        for key in ("stage", "task"):
            value = entry.get(key, "")
            if not isinstance(value, str) or len(value) > 500:
                raise ValueError("Слишком длинная запись")
            projects[ident][key] = value.strip()
        done = entry.get("done", [])
        if not isinstance(done, list) or any(not isinstance(x, str) or not re.fullmatch(r"[a-z][a-z0-9_-]{0,39}", x) for x in done):
            raise ValueError("Некорректная отметка")
        projects[ident]["done"] = list(dict.fromkeys(done))
    order = data.get("order", [])
    if not isinstance(order, list) or any(not isinstance(x, str) or not re.fullmatch(r"\d{1,4}", x) for x in order):
        raise ValueError("Некорректный порядок")
    mode = data.get("mode", "priority")
    if mode not in ("priority", "manual"):
        raise ValueError("Некорректная сортировка")
    focus = data.get("focus", {})
    if not isinstance(focus, dict):
        raise ValueError("Некорректный фокус")
    day = focus.get("date", "")
    if day:
        date.fromisoformat(day)
    ids, done = focus.get("ids", []), focus.get("done", [])
    if (not isinstance(ids, list) or len(ids) > 5 or not isinstance(done, list)
            or any(not isinstance(x, str) or not re.fullmatch(r"\d{1,4}", x) for x in ids + done)):
        raise ValueError("Некорректный список фокуса")
    result = {"projects": projects, "order": list(dict.fromkeys(order)), "mode": mode,
              "focus": {"date": day, "ids": list(dict.fromkeys(ids)), "done": [x for x in done if x in ids]}}
    with LOCK:
        fd, name = tempfile.mkstemp(prefix=".portfolio-prefs-", dir=PATH.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as out:
                json.dump(result, out, ensure_ascii=False, indent=2)
                out.flush()
                os.fsync(out.fileno())
            os.replace(name, PATH)
        finally:
            if os.path.exists(name):
                os.unlink(name)
    return result
