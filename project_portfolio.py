"""Read-only Google Sheets refresh for the local project portfolio."""
import hashlib
import json
import os
import re
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PATH = ROOT / ".jarvis-control" / "project-portfolio.json"
SHEET_ID = os.environ.get("JARVIS_SHEET_ID", "")
SHEET_RANGE = os.environ.get("JARVIS_SHEET_RANGE", "'Реестр проектов'!A5:I")
SOURCE = f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/edit#gid=0" if SHEET_ID else ""
LOCK = threading.Lock()


def parse_rows(rows, previous, now):
    old = {p["id"]: p for p in previous.get("projects", [])}
    projects = []
    for row in rows:
        cells = row.get("values", [])
        def cell(i):
            return cells[i] if i < len(cells) else {}
        def value(i):
            return str(cell(i).get("formattedValue") or "").strip()
        ident, name = value(0), value(1)
        if not re.fullmatch(r"\d{1,4}", ident) or not name:
            continue
        passport = cell(6).get("hyperlink", "")
        if not passport:
            formula = cell(6).get("userEnteredValue", {}).get("formulaValue", "")
            match = re.search(r'HYPERLINK\("([^"]+)"', formula, re.I)
            passport = match.group(1) if match else ""
        note_hash = hashlib.sha256(value(8).encode()).hexdigest()
        prior = old.get(ident, {})
        unchanged = (prior.get("noteHash") == note_hash and prior.get("name") == name
                     and prior.get("status") == value(4))
        project = dict(id=ident, name=name, origin=value(2), owner=value(3),
                       status=value(4), deadline=value(5), passport=passport,
                       priority=value(7), noteHash=note_hash)
        if unchanged:
            project.update(action=prior.get("action", ""), related=prior.get("related", ""))
        else:
            project.update(action="Сверить обновлённый комментарий в Реестре и уточнить следующий шаг.",
                           related="Паспорт проекта · требуется сверка изменений")
        if prior.get("deferUntil"):
            project["deferUntil"] = prior["deferUntil"]
        projects.append(project)
    if not projects:
        raise ValueError("Пустой Реестр")
    return dict(schema=1, readAt=now, source=SOURCE, projects=projects)


def read():
    try:
        return json.loads(PATH.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"schema": 1, "readAt": "", "source": SOURCE, "projects": []}


def refresh():
    if not re.fullmatch(r"[A-Za-z0-9_-]{10,200}", SHEET_ID):
        raise ValueError("Set JARVIS_SHEET_ID before connecting Google Sheets.")
    if not LOCK.acquire(blocking=False):
        raise ValueError("Обновление уже идёт")
    try:
        try:
            import google.auth
            from google.auth.transport.requests import AuthorizedSession
            credentials, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/spreadsheets.readonly"])
        except Exception:
            raise ValueError("Локальный доступ Google Sheets не настроен. Доступен сохранённый срез.") from None
        try:
            with AuthorizedSession(credentials) as session:
                response = session.get(
                    f"https://sheets.googleapis.com/v4/spreadsheets/{SHEET_ID}",
                    params={"ranges": SHEET_RANGE, "includeGridData": "true",
                            "fields": "sheets(data(rowData(values(formattedValue,hyperlink,userEnteredValue)))"},
                    timeout=25)
                response.raise_for_status()
                rows = response.json()["sheets"][0]["data"][0]["rowData"]
        except Exception:
            raise ValueError("Google Sheets недоступен или не хватает доступа. Срез сохранён.") from None
        previous = read()
        PATH.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        result = parse_rows(rows, previous, datetime.now(timezone.utc).isoformat())
        fd, temporary = tempfile.mkstemp(prefix=".portfolio-", dir=PATH.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as out:
                json.dump(result, out, ensure_ascii=False, indent=2)
                out.write("\n")
                out.flush()
                os.fsync(out.fileno())
            os.replace(temporary, PATH)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
        return result
    finally:
        LOCK.release()
