"""Local project discussion notes and checklists for Control."""
import argparse
import fcntl
import json
import os
import re
import tempfile
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

PATH = Path(__file__).resolve().parent.parent / ".jarvis-control" / "project-discussions.json"
IDENT = re.compile(r"\d{1,4}\Z")
ITEM = re.compile(r"[a-z][a-z0-9_-]{0,39}\Z")


def read():
    try:
        return json.loads(PATH.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"projects": {}}


def text(value, limit=500):
    if not isinstance(value, str) or len(value) > limit:
        raise ValueError("Некорректный текст")
    return value.strip()


def apply(ident, patch):
    if not isinstance(ident, str) or not IDENT.fullmatch(ident) or not isinstance(patch, dict):
        raise ValueError("Некорректный проект")
    if set(patch) - {"stage", "task", "related", "upsert", "remove", "waitingUpsert", "waitingClose"}:
        raise ValueError("Неизвестное поле")
    with open(PATH.with_suffix(".lock"), "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        data = read()
        project = data["projects"].setdefault(ident, {"checklist": []})
        for key in ("stage", "task", "related"):
            if key in patch:
                project[key] = text(patch[key])
        items = {item["id"]: item for item in project.get("checklist", [])}
        additions, removals = patch.get("upsert", []), patch.get("remove", [])
        if not isinstance(additions, list) or not isinstance(removals, list):
            raise ValueError("Некорректный чек-лист")
        for item in additions:
            if not isinstance(item, dict) or not isinstance(item.get("id"), str) or not ITEM.fullmatch(item["id"]):
                raise ValueError("Некорректный идентификатор задачи")
            current = dict(items.get(item["id"], {"id": item["id"]}))
            if "text" in item:
                current["text"] = text(item["text"], 240)
            if not current.get("text"):
                raise ValueError("У задачи должен быть текст")
            if "url" in item:
                url = text(item["url"], 1500)
                parsed = urlsplit(url)
                if url and (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password):
                    raise ValueError("Нужна HTTPS-ссылка")
                current["url"] = url
            items[item["id"]] = current
        for key in removals:
            if not isinstance(key, str) or not ITEM.fullmatch(key):
                raise ValueError("Некорректный идентификатор задачи")
            items.pop(key, None)
        waiting = {item["id"]: dict(item) for item in project.get("waiting", [])}
        updates, closed = patch.get("waitingUpsert", []), patch.get("waitingClose", [])
        if not isinstance(updates, list) or not isinstance(closed, list):
            raise ValueError("Некорректное ожидание")
        for item in updates:
            if not isinstance(item, dict) or not isinstance(item.get("id"), str) or not ITEM.fullmatch(item["id"]):
                raise ValueError("Некорректный идентификатор ожидания")
            entry = dict(waiting.get(item["id"], {"id": item["id"], "status": "open"}))
            for key in ("what", "who"):
                if key in item:
                    entry[key] = text(item[key], 240)
            if not entry.get("what"):
                raise ValueError("Укажите, что ожидаем")
            for key in ("since", "followup"):
                if key in item:
                    value = text(item[key], 10)
                    if value:
                        date.fromisoformat(value)
                    entry[key] = value
            entry["status"] = "open"
            waiting[item["id"]] = entry
        for key in closed:
            if not isinstance(key, str) or not ITEM.fullmatch(key):
                raise ValueError("Некорректный идентификатор ожидания")
            if key in waiting:
                waiting[key]["status"] = "closed"
        project["waiting"] = list(waiting.values())
        project["checklist"] = list(items.values())
        project["updatedAt"] = datetime.now(timezone.utc).isoformat()
        fd, tmp = tempfile.mkstemp(prefix=".discussions-", dir=PATH.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as out:
                json.dump(data, out, ensure_ascii=False, indent=2)
                out.write("\n")
                out.flush()
                os.fsync(out.fileno())
            os.replace(tmp, PATH)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)
    return project


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Локальные обсуждения проектов Control")
    parser.add_argument("action", choices=["show", "apply"])
    parser.add_argument("project")
    args = parser.parse_args()
    try:
        if args.action == "apply":
            import sys
            result = apply(args.project, json.load(sys.stdin))
        else:
            result = read()["projects"].get(args.project, {})
        print(json.dumps({"ok": True, "project": result}, ensure_ascii=False))
    except (ValueError, OSError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        raise SystemExit(1)
