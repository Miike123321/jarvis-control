"""Local J.A.R.V.I.S. control panel and runtime event journal."""
from __future__ import annotations

import argparse
import difflib
import hashlib
import html
import json
import os
import re
import sqlite3
import subprocess
import threading
import uuid
from contextlib import closing
from datetime import datetime, timedelta, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from dify_bridge import local_status as dify_local_status
import telegram_workspace
import project_portfolio
import portfolio_preferences
import portfolio_discussions
import setup_status
import system_topology
import project_checklist,project_actions
import workspace_decisions
import storyboard
import project_chat
import gateway_live
import harness_recovery
import offline_project
import cloud_project_ops
import route_policy
import dot_artifact
import intake_publish
import project_change
import watch_runtime
import artifact_export
import drive_oauth
import project_intake_runner
import project_bundle
from workflows import default_project, validate_plan, ensure_reviewer
from efficiency import (DEFAULT_EVAL_RULES, DEFAULT_PRICING, REVIEWER, TASK,
                        auto_estimate_usage, build_cost_advisor, build_spans, detect_loops, evaluate_assertions,
                        normalize_usage, redact_secrets, review)

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
HOME = Path.home()
ROLES = {
    "architect": ("Architect", "Маршрутизация", "AR"),
    "telegramm": ("Telegramm", "Сбор и проверка сообщений", "TG"),
    "pm": ("Project Manager", "Проекты и этапы", "PM"),
    "secretary": ("Secretary", "Сводки и поручения", "SE"),
    "ba": ("Business Analyst", "Требования и бизнес-правила", "BA"),
    "po": ("Project Operations", "Реестр, паспорта и карточки", "PO"),
    "analyst": ("Analyst", "Проверка данных и метрик", "AN"),
    "researcher": ("Researcher", "Исследования и источники", "RE"),
    "reporter": ("Reporter", "Новости и дайджесты", "RP"),
    "it": ("IT", "Техническое исполнение", "IT"),
    "keeper": ("Control Keeper", "Развитие J.A.R.V.I.S. Control и GitHub-аудит", "CK"),
    REVIEWER: ("Efficiency Auditor", "Экономия токенов, качество и архитектура", "EA"),
}
CORE_SKILLS = {
    "core": "Core", "intelligence": "Intelligence", "project-management": "Project Management",
    "morning-routine": "Morning Routine", "jarvis-evening-routine": "Evening Routine",
    "jarvis-business-analysis": "Business Analysis", "compliance": "Compliance",
    "jarvis-pm-po": "PM / PO", "jarvis-tz": "Функциональное ТЗ",
    "manage-project-registry": "Реестр проектов", "miro-board": "Miro Board",
    "jarvis-control-keeper": "Control Keeper",
}
PLUGINS = {
    "jarvis-core": ("J.A.R.V.I.S. Core", "Плагин ChatGPT"),
    "gemini-core": ("Gemini", "Исполнитель Google"),
    "telegram-bridge": ("Telegram Bridge", "Локальная интеграция"),
    "collector-store": ("Журнал Collector", "Локальная SQLite"),
    "google-drive": ("Google Drive", "Коннектор Workspace"),
    "google-docs": ("Google Docs", "Коннектор Workspace"),
    "google-sheets": ("Google Sheets", "Коннектор Workspace"),
    "google-gmail": ("Gmail", "Коннектор Workspace"),
    "google-calendar": ("Google Calendar", "Коннектор Workspace"),
    "local-files": ("Файлы Mac", "Локальный доступ"),
    "local-shell": ("Терминал Mac", "Локальный доступ"),
    "obsidian": ("Obsidian RAM", "Оперативная память"),
    "web-search": ("Поиск и веб", "Инструмент Gemini"),
    "trello": ("Trello", "Коннектор"),
    "remote-desktop-commander": ("Desktop Commander", "Коннектор ChatGPT"),
    "remote-mcp-air": ("Jarvis Control Remote (Air)", "Remote MCP · Tailscale"),
    "remote-mcp-pro": ("Jarvis Control Pro (Pro)", "Remote MCP · Tailscale"),
    "n8n": ("n8n", "Оркестратор"),
    "github": ("GitHub", "Коннектор"),
    "miro": ("Miro", "Коннектор"),
    "automations": ("ChatGPT Automations", "Планировщик"),
    "exa": ("Exa", "Коннектор ChatGPT"),
    "firecrawl": ("Firecrawl", "Коннектор ChatGPT"),
}
AUDIT = (
    ("architect", "Проверить доступ к журналу Collector"),
    ("telegramm", "Прочитать охват, ошибки и очередь анализа"),
    ("secretary", "Сформировать итог проверки"),
)
KINDS = ("run_started", "handoff", "agent_started", "agent_finished", "agent_failed",
         "skill_started", "skill_finished", "skill_failed",
         "plugin_started", "plugin_finished", "plugin_failed", "run_finished", "run_failed")


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def read_collector(base, limit=1):
    path = base / "sync.sqlite3"
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=2)) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute("BEGIN")
        rows = conn.execute(
            """SELECT run_id, scan_started_utc, scan_finished_utc, status, checked_chats,
                      read_errors, inserted_messages
               FROM runs ORDER BY scan_started_utc DESC LIMIT ?""", (limit,)
        ).fetchall()
        pending = conn.execute("SELECT count(*) FROM messages WHERE analysis_status='pending'").fetchone()[0]
    with (base / "config.json").open() as config:
        allowed = json.load(config)["allowed"]
    return [dict(row) for row in rows], pending, len(allowed)


class Journal:
    def __init__(self, location, collector):
        self.location = location
        self.collector = collector
        self.location.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.cached_collector = None
        with closing(self.connect()) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS profiles (id TEXT PRIMARY KEY, config TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS workflows (id TEXT PRIMARY KEY, config TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS run_projects (run TEXT PRIMARY KEY, project TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS run_sources (run TEXT PRIMARY KEY, source TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS efficiency_reviews (run TEXT PRIMARY KEY, report TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS model_pricing (
                    model TEXT PRIMARY KEY, input_usd REAL NOT NULL,
                    cached_usd REAL NOT NULL, output_usd REAL NOT NULL, updated TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS eval_rules (
                    id TEXT PRIMARY KEY, enabled INTEGER NOT NULL, threshold REAL, updated TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS failure_patterns (
                    fingerprint TEXT PRIMARY KEY,
                    category TEXT NOT NULL,
                    title TEXT NOT NULL,
                    detail TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    count INTEGER NOT NULL DEFAULT 1,
                    resolved INTEGER NOT NULL DEFAULT 0,
                    first_seen TEXT NOT NULL,
                    last_seen TEXT NOT NULL,
                    last_run TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS skill_versions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    skill TEXT NOT NULL,
                    sha256 TEXT NOT NULL,
                    content TEXT NOT NULL,
                    lines INTEGER NOT NULL,
                    created TEXT NOT NULL,
                    UNIQUE(skill, sha256)
                );
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS run_skills (
                    run TEXT NOT NULL,
                    skill TEXT NOT NULL,
                    sha256 TEXT NOT NULL,
                    PRIMARY KEY (run, skill)
                );
                CREATE TABLE IF NOT EXISTS events (
                    seq INTEGER PRIMARY KEY, run TEXT NOT NULL, time TEXT NOT NULL,
                    kind TEXT NOT NULL, agent TEXT, target TEXT, resource TEXT, message TEXT NOT NULL,
                    payload TEXT
                );
                CREATE INDEX IF NOT EXISTS events_run ON events(run, seq);
            """)
            columns = {row["name"] for row in db.execute("PRAGMA table_info(events)")}
            if "payload" not in columns:
                db.execute("ALTER TABLE events ADD COLUMN payload TEXT")
            self.fts_enabled = False
            try:
                db.executescript("""
                    CREATE VIRTUAL TABLE IF NOT EXISTS events_fts USING fts5(
                        run, kind, agent, target, resource, message, payload,
                        content='events', content_rowid='seq'
                    );
                    CREATE TRIGGER IF NOT EXISTS events_ai AFTER INSERT ON events BEGIN
                        INSERT INTO events_fts(rowid, run, kind, agent, target, resource, message, payload)
                        VALUES (new.seq, new.run, new.kind, COALESCE(new.agent,''), COALESCE(new.target,''),
                                COALESCE(new.resource,''), new.message, COALESCE(new.payload,''));
                    END;
                    CREATE TRIGGER IF NOT EXISTS events_ad AFTER DELETE ON events BEGIN
                        INSERT INTO events_fts(events_fts, rowid, run, kind, agent, target, resource, message, payload)
                        VALUES ('delete', old.seq, old.run, old.kind, COALESCE(old.agent,''), COALESCE(old.target,''),
                                COALESCE(old.resource,''), old.message, COALESCE(old.payload,''));
                    END;
                """)
                if db.execute("SELECT count(*) FROM events_fts").fetchone()[0] == 0 and db.execute("SELECT count(*) FROM events").fetchone()[0] > 0:
                    db.execute("INSERT INTO events_fts(events_fts) VALUES('rebuild')")
                self.fts_enabled = True
            except sqlite3.Error:
                self.fts_enabled = False
            db.execute("""INSERT INTO events(run,time,kind,message)
                          SELECT run,?,'run_failed','Локальный запуск прерван перезапуском панели'
                          FROM events GROUP BY run
                          HAVING substr(run,1,6)='audit-' AND
                                 sum(kind IN ('run_finished','run_failed'))=0""", (utc(),))
            self._sync_skill_versions(db)
            self._backfill_failures(db)

    def pricing(self):
        catalog = {model: dict(rule) for model, rule in DEFAULT_PRICING.items()}
        with closing(self.connect()) as db:
            for row in db.execute("SELECT model, input_usd, cached_usd, output_usd FROM model_pricing"):
                catalog[row["model"]] = {
                    "input_usd": float(row["input_usd"]),
                    "cached_usd": float(row["cached_usd"]),
                    "output_usd": float(row["output_usd"]),
                }
        return catalog

    def save_pricing(self, data):
        if not isinstance(data, dict):
            raise ValueError("Ожидается объект тарифа модели")
        model = data.get("model")
        if not isinstance(model, str) or not re.fullmatch(r"[a-zA-Z0-9_.:-]{1,80}", model.strip()):
            raise ValueError("Укажите корректное имя модели")
        model = model.strip()
        parsed = {}
        for key in ("input_usd", "cached_usd", "output_usd"):
            val = data.get(key)
            if type(val) not in (int, float) or not 0 <= float(val) < 10000:
                raise ValueError("Тариф должен быть неотрицательным числом USD за 1M токенов")
            parsed[key] = round(float(val), 6)
        with closing(self.connect()) as db, db:
            db.execute(
                "INSERT OR REPLACE INTO model_pricing VALUES(?,?,?,?,?)",
                (model, parsed["input_usd"], parsed["cached_usd"], parsed["output_usd"], utc()),
            )
        return self.pricing()

    def eval_rules(self):
        catalog = {key: dict(rule) for key, rule in DEFAULT_EVAL_RULES.items()}
        with closing(self.connect()) as db:
            for row in db.execute("SELECT id, enabled, threshold FROM eval_rules"):
                if row["id"] in catalog:
                    catalog[row["id"]]["enabled"] = bool(row["enabled"])
                    if row["threshold"] is not None:
                        catalog[row["id"]]["threshold"] = float(row["threshold"])
        return catalog

    def save_eval_rule(self, data):
        if not isinstance(data, dict):
            raise ValueError("Ожидается объект правила проверки")
        rule_id = data.get("id")
        if rule_id not in DEFAULT_EVAL_RULES:
            raise ValueError("Неизвестное правило проверки")
        enabled = data.get("enabled")
        if type(enabled) is not bool:
            raise ValueError("Укажите состояние правила (enabled)")
        threshold = data.get("threshold")
        if DEFAULT_EVAL_RULES[rule_id]["threshold"] is not None:
            if type(threshold) not in (int, float) or not 0 <= float(threshold) < 100000:
                raise ValueError("Порог должен быть неотрицательным числом")
            threshold = round(float(threshold), 4)
        else:
            threshold = None
        with closing(self.connect()) as db, db:
            db.execute(
                "INSERT OR REPLACE INTO eval_rules VALUES(?,?,?,?)",
                (rule_id, 1 if enabled else 0, threshold, utc()),
            )
        return self.eval_rules()

    def connect(self):
        db = sqlite3.connect(self.location, timeout=5)
        db.row_factory = sqlite3.Row
        return db

    def profile(self, key, config=None):
        name, role, initials = ROLES[key]
        return {"id": key, "name": name, "role": role, "initials": initials, "enabled": True,
                "notes": "", "instructions": "", "skill": "jarvis-control-keeper" if key == "keeper" else "jarvis-" + key, **(config or {})}

    def profiles(self):
        with closing(self.connect()) as db:
            saved = {row["id"]: json.loads(row["config"]) for row in db.execute("SELECT * FROM profiles")}
        return [self.profile(role, saved.get(role)) for role in ROLES]

    def save_profile(self, key, data):
        if key not in ROLES or not isinstance(data, dict):
            raise ValueError("Профиль не найден")
        name, enabled, notes = data.get("name"), data.get("enabled"), data.get("notes")
        instructions = data.get("instructions", "")
        if (not isinstance(name, str) or not name.strip() or len(name) > 70
                or type(enabled) is not bool or not isinstance(notes, str) or len(notes) > 4000
                or not isinstance(instructions, str) or len(instructions) > 8000):
            raise ValueError("Проверьте поля профиля и допустимую длину текста")
        if key == REVIEWER and not enabled:
            raise ValueError("Аудит обязателен в конце каждого прогона")
        config = {"name": name.strip(), "enabled": enabled, "notes": notes, "instructions": instructions}
        with closing(self.connect()) as db, db:
            db.execute("INSERT OR REPLACE INTO profiles VALUES(?,?)", (key, json.dumps(config)))
        return self.profile(key, config)

    def workflow(self):
        project = default_project()
        with closing(self.connect()) as db:
            row = db.execute("SELECT config FROM workflows WHERE id=?", (project["id"],)).fetchone()
        if row:
            project.update(json.loads(row["config"]))
        return ensure_reviewer(project)

    def save_workflow(self, key, data):
        project = default_project()
        if key != project["id"]:
            raise ValueError("Проект не найден")
        plan = ensure_reviewer(validate_plan(data, ROLES))
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT config FROM workflows WHERE id=?", (key,)).fetchone()
            revision = json.loads(row["config"])["revision"] if row else 0
            if plan["revision"] != revision:
                raise ValueError("Маршрут уже изменён. Обновите страницу")
            plan["revision"] += 1
            db.execute("INSERT OR REPLACE INTO workflows VALUES(?,?)", (key, json.dumps(plan)))
        return {**project, **plan}

    def emit(self, data, *, internal=False):
        if not isinstance(data, dict):
            raise ValueError("Ожидается объект события")
        run, kind, agent, target, resource, message, payload = (
            data.get(key) for key in ("run", "kind", "agent", "target", "resource", "message", "payload")
        )
        if (not isinstance(run, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,100}", run)
                or (not internal and run.startswith(("audit-", "telegram-", "collector-")))
                or kind not in KINDS or not isinstance(message, str) or not message.strip() or len(message) > 700):
            raise ValueError("Проверьте идентификатор, тип и описание события")
        if payload is not None:
            if not isinstance(payload, str) or len(payload) > 32_000:
                raise ValueError("Текст передачи должен быть строкой до 32 000 символов")
            payload = redact_secrets(payload.strip()) or None
        message = redact_secrets(message.strip())
        for role in (agent, target):
            if role is not None and (not isinstance(role, str) or role not in ROLES):
                raise ValueError("Неизвестная роль")
        if not internal and (agent == REVIEWER or target == REVIEWER):
            raise ValueError("Аудитор запускается автоматически при завершении")
        if kind.startswith(("agent_", "skill_", "plugin_", "handoff")) and agent is None:
            raise ValueError("Укажите агента")
        if kind == "handoff" and (target is None or target == agent):
            raise ValueError("Укажите получателя задачи")
        if kind.startswith(("skill_", "plugin_")) and (
                not isinstance(resource, str) or not re.fullmatch(r"[a-zA-Z0-9_.:-]{1,100}", resource)):
            raise ValueError("Укажите идентификатор навыка или плагина")
        source = data.get("source")
        if source is not None and (not isinstance(source, str) or not source.strip() or len(source) > 60):
            raise ValueError("Укажите корректное имя исполнителя (до 60 символов)")
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            previous = db.execute("SELECT kind FROM events WHERE run=? ORDER BY seq DESC LIMIT 1", (run,)).fetchone()
            if ((previous is None) != (kind == "run_started")
                    or (previous and previous["kind"] in ("run_finished", "run_failed"))):
                raise ValueError("Нужен новый запуск или ещё открытый журнал")
            if kind == "run_started":
                if data.get("project") is not None:
                    proj = data["project"]
                    if not isinstance(proj, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", proj):
                        raise ValueError("Неизвестный проект")
                    db.execute("INSERT OR REPLACE INTO run_projects VALUES(?,?)", (run, proj))
                if source is not None:
                    db.execute("INSERT OR REPLACE INTO run_sources VALUES(?,?)", (run, source.strip()))
                for sk, sha in self._sync_skill_versions(db).items():
                    db.execute("INSERT OR REPLACE INTO run_skills VALUES(?,?,?)", (run, sk, sha))
            report = None
            if kind in ("run_finished", "run_failed"):
                src_row = db.execute("SELECT source FROM run_sources WHERE run=?", (run,)).fetchone()
                run_source = src_row["source"] if src_row else (
                    "Локальный запуск" if run.startswith("audit-")
                    else "Gemini" if run.startswith("gemini-")
                    else "ChatGPT" if run.startswith("chatgpt-")
                    else source
                )
                prior_events = [dict(row) for row in db.execute("SELECT * FROM events WHERE run=? ORDER BY seq", (run,))]
                prior_events.append({"kind": kind, "message": message.strip(), "payload": payload})
                if data.get("no_auto_cost"):
                    usage = normalize_usage(data.get("usage"), self.pricing())
                else:
                    usage = auto_estimate_usage(prior_events, source=run_source, existing_usage=data.get("usage"), pricing=self.pricing())
                verification = data.get("verification")
                if verification is not None and (not isinstance(verification, str) or len(verification) > 2000):
                    raise ValueError("Проверьте описание приёмки")
                report = self.finish_review(db, run, kind, usage, verification)
            db.execute("""INSERT INTO events(run,time,kind,agent,target,resource,message,payload)
                          VALUES(?,?,?,?,?,?,?,?)""",
                       (run, utc(), kind, agent, target, resource, message.strip(), payload))
        return report

    def finish_review(self, db, run, kind, usage, verification):
        events = [dict(row) for row in db.execute("SELECT * FROM events WHERE run=? ORDER BY seq", (run,))]
        stamp = utc()
        report = review(events, "done" if kind == "run_finished" else "failed", stamp, usage, verification, self.eval_rules())
        sender = next((event["agent"] for event in reversed(events)
                       if event["agent"] and event["kind"].startswith("agent_")), None)
        if sender:
            db.execute("INSERT INTO events(run,time,kind,agent,target,message) VALUES(?,?,?,?,?,?)",
                       (run, stamp, "handoff", sender, REVIEWER, "Журнал выполнения передан аудитору"))
        db.execute("INSERT INTO events(run,time,kind,agent,message) VALUES(?,?,?,?,?)",
                   (run, stamp, "agent_started", REVIEWER, TASK))
        db.execute("INSERT INTO efficiency_reviews VALUES (?,?)", (run, json.dumps(report, ensure_ascii=False)))
        self._record_failures(db, run, events, report, stamp)
        self._notify_run_result(db, run, kind, report)
        db.execute("INSERT INTO events(run,time,kind,agent,message) VALUES(?,?,?,?,?)",
                   (run, utc(), "agent_finished", REVIEWER,
                    f"Сформировано предложений: {len(report['recommendations'])}"))
        return report

    def collector_runs(self):
        try:
            rows, pending, expected = read_collector(self.collector, 12)
            self.cached_collector = rows, pending, expected
            issue = None
        except (OSError, ValueError, KeyError, sqlite3.Error) as exc:
            issue = type(exc).__name__
            rows, pending, expected = self.cached_collector or ([], None, None)
        runs = []
        for row in rows:
            before, after = row["scan_started_utc"], row["scan_finished_utc"]
            event = {"agent": "telegramm", "target": None, "resource": "telegram-bridge"}
            events = [
                dict(event, time=before, kind="agent_started", message="Collector запустил обработку разрешённых чатов"),
                dict(event, time=before, kind="plugin_started", message="Telegram Bridge запущен для чтения сообщений"),
            ]
            status = "running"
            if after:
                status = "done" if row["status"] == "complete" else "failed"
                suffix = "finished" if status == "done" else "failed"
                events += [
                    dict(event, time=after, kind="plugin_" + suffix,
                         message=f"Проверено чатов: {row['checked_chats']} · ошибок: {row['read_errors']}"),
                    dict(event, time=after, kind="agent_" + suffix,
                         message=f"Добавлено сообщений: {row['inserted_messages']}"),
                ]
            runs.append({"id": row["run_id"], "title": "Сбор Telegram", "source": "Mac Collector", "status": status,
                         "started": before, "events": events})
        return runs, {"latest": rows[0] if rows else None, "pending": pending, "expected": expected, "issue": issue}

    def snapshot(self):
        collector_runs, collector = self.collector_runs()
        with closing(self.connect()) as db:
            # Include every active execution, plus recent history.
            rows = db.execute("""
                WITH recent AS (
                    SELECT run FROM events GROUP BY run
                    ORDER BY sum(kind IN ('run_finished','run_failed'))=0 DESC, max(seq) DESC LIMIT 120
                )
                SELECT * FROM events WHERE run IN (SELECT run FROM recent) ORDER BY seq
            """).fetchall()
            projects = {row["run"]: row["project"] for row in db.execute("SELECT * FROM run_projects")}
            sources = {row["run"]: row["source"] for row in db.execute("SELECT * FROM run_sources")}
            reports = {row["run"]: json.loads(row["report"]) for row in db.execute("SELECT * FROM efficiency_reviews")}
        runs = {}
        for row in rows:
            run_id = row["run"]
            default_source = (
                "Локальный запуск" if run_id.startswith("audit-")
                else "Gemini" if run_id.startswith("gemini-")
                else "ChatGPT" if run_id.startswith("chatgpt-")
                else "Внешний исполнитель"
            )
            run = runs.setdefault(run_id, {
                "id": run_id, "title": row["message"], "started": row["time"],
                "source": sources.get(run_id, default_source),
                "status": "running", "events": [],
            })
            run["events"].append(dict(row))
            if row["kind"] in ("run_finished", "run_failed"):
                run["status"] = "done" if row["kind"] == "run_finished" else "failed"

        def classify_run(run):
            rid = run["id"]
            src = run.get("source") or ""
            if src == "Mac Collector" or rid.startswith("collector-"):
                return "collector"
            if src in ("Chrome CDP", "Freefall") or re.fullmatch(r"(cdp|ff)-[0-9a-f]{32}", rid):
                return "command"
            return "session"

        rank_order = {"session": 0, "command": 1, "collector": 2}
        all_runs = [*runs.values(), *collector_runs]
        for run in all_runs:
            run["session_type"] = classify_run(run)
            run["ended"] = run["events"][-1]["time"] if run["events"] else run["started"]
        all_runs.sort(key=lambda run: run["ended"], reverse=True)
        all_runs.sort(key=lambda run: rank_order.get(run["session_type"], 9))
        for run in all_runs:
            active = {}
            for event in run["events"]:
                prefix, _, suffix = event["kind"].partition("_")
                key = (prefix, event["agent"], event["resource"] if prefix != "agent" else None)
                if prefix in ("agent", "skill", "plugin") and suffix == "started":
                    active[key] = active.get(key, 0) + 1
                elif prefix in ("agent", "skill", "plugin") and suffix in ("finished", "failed"):
                    active[key] = max(0, active.get(key, 0) - 1)
            run["active"] = [list(key) for key, count in active.items() if count and run["status"] == "running"]
        plugins = dict(PLUGINS)
        skills = {**{"jarvis-" + key: role[0] for key, role in ROLES.items()}, **CORE_SKILLS}
        for run in all_runs:
            for event in run["events"]:
                if event["kind"].startswith("plugin_"):
                    plugins.setdefault(event["resource"], (event["resource"], "Из журнала"))
                if event["kind"].startswith("skill_"):
                    skills.setdefault(event["resource"], event["resource"])
        rules = self.eval_rules()
        total_cost = 0.0
        total_input = 0
        total_output = 0
        measured_runs = 0
        by_source = {}
        for run in all_runs:
            run["project"] = projects.get(run["id"])
            run["review"] = reports.get(run["id"])
            if run["review"] is None and run["status"] != "running":
                run["review"] = review(run["events"], run["status"], run["events"][-1]["time"], eval_rules=rules)
                run["review"]["mode"] = "Ретроспективный анализ доступного журнала"
            elif run["review"] is not None:
                clean_events = [ev for ev in run["events"] if ev.get("agent") != REVIEWER and ev.get("target") != REVIEWER]
                run["review"]["evals"] = evaluate_assertions(
                    clean_events, run["status"], run["review"].get("metrics") or {},
                    (run["review"].get("assessment") or {}).get("verification"), rules
                )
                if "spans" not in run["review"]:
                    run["review"]["spans"] = build_spans(clean_events, run["review"].get("generated"), run["review"].get("metrics") or {})
                if "loops" not in run["review"]:
                    run["review"]["loops"] = detect_loops(clean_events)
                if "waste" not in run["review"]:
                    run["review"]["waste"] = []
            metrics = (run.get("review") or {}).get("metrics") or {}
            src = run.get("source") or "Внешний исполнитель"
            bucket = by_source.setdefault(src, {"runs": 0, "measured": 0, "cost_usd": 0.0, "tokens": 0})
            bucket["runs"] += 1
            inp = int(metrics.get("input_tokens") or 0)
            out = int(metrics.get("output_tokens") or 0)
            total_input += inp
            total_output += out
            bucket["tokens"] += inp + out
            if metrics.get("cost_usd") is not None:
                cost_val = float(metrics["cost_usd"])
                total_cost += cost_val
                measured_runs += 1
                bucket["measured"] += 1
                bucket["cost_usd"] = round(bucket["cost_usd"] + cost_val, 6)
        cost_summary = {
            "total_cost_usd": round(total_cost, 6),
            "total_input_tokens": total_input,
            "total_output_tokens": total_output,
            "measured_runs": measured_runs,
            "total_runs": len(all_runs),
            "by_source": by_source,
        }
        return {"runs": all_runs, "collector": collector, "profiles": self.profiles(), "skills": skills,
                "plugins": plugins, "workflows": [self.workflow()],
                "pricing": self.pricing(), "cost_summary": cost_summary, "eval_rules": rules,
                "health": self.health_summary(all_runs), "skill_registry": self.skill_registry(all_runs), "cost_advisor": build_cost_advisor(all_runs, self.pricing()), "settings": self.get_settings()}

    def start_audit(self):
        run = "audit-" + uuid.uuid4().hex[:12]

        def log(kind, message, **fields):
            self.emit({"run": run, "kind": kind, "message": message, **fields}, internal=True)

        log("run_started", "Диагностика Telegram Collector")
        profiles = {profile["id"]: profile for profile in self.profiles()}

        def execute():
            previous = agent = resource = None
            try:
                for agent, action in AUDIT:
                    if previous:
                        log("handoff", action, agent=previous, target=agent)
                    if not profiles[agent]["enabled"]:
                        log("agent_failed", "Роль выключена в настройках панели", agent=agent)
                        log("run_failed", "Выполнение остановлено на выключенной роли")
                        return
                    log("agent_started", action, agent=agent)
                    if agent == "architect":
                        if not (self.collector / "sync.sqlite3").is_file():
                            raise FileNotFoundError()
                        result = "Локальный журнал найден"
                    elif agent == "telegramm":
                        resource = "collector-store"
                        log("plugin_started", "Чтение локального журнала Telegram Collector", agent=agent, resource=resource)
                        rows, pending, expected = read_collector(self.collector)
                        if not rows:
                            raise LookupError()
                        latest = rows[0]
                        result = f"{latest['checked_chats']} из {expected} чатов · ошибок: {latest['read_errors']}"
                        log("plugin_finished", result, agent=agent, resource=resource)
                        resource = None
                    else:
                        result = f"Collector: {result} · в очереди анализа: {pending}"
                    log("agent_finished", result, agent=agent)
                    previous = agent
                complete = latest["status"] == "complete" and latest["checked_chats"] == expected and not latest["read_errors"]
                log("run_finished" if complete else "run_failed", result,
                    usage={"input_tokens": 0, "output_tokens": 0, "cached_input_tokens": 0, "cost_usd": 0},
                    verification="Охват, статус и ошибки сверены с локальной SQLite Collector")
            except Exception as exc:
                message = "Проверка остановлена · " + type(exc).__name__
                if resource:
                    log("plugin_failed", message, agent=agent, resource=resource)
                log("agent_failed", message, agent=agent)
                log("run_failed", message)

        threading.Thread(target=execute, daemon=True).start()
        return run

    def search_events(self, query, agent=None, limit=30):
        q = (query or "").strip()
        if not q:
            return {"query": "", "engine": "fts5" if self.fts_enabled else "like", "results": []}
        limit = max(1, min(int(limit or 30), 100))
        with closing(self.connect()) as db:
            if self.fts_enabled:
                safe_tokens = [re.sub(r"[^\wа-яёіїєґ-]", "", tok) for tok in q.split()]
                safe_tokens = [f'"{tok}"*' for tok in safe_tokens if tok]
                fts_q = " AND ".join(safe_tokens)
                if not fts_q:
                    return {"query": q, "engine": "fts5", "results": []}
                sql = """
                    SELECT e.seq, e.run, e.time, e.kind, e.agent, e.target, e.resource, e.message,
                           substr(COALESCE(e.payload, ''), 1, 240) AS snippet
                    FROM events_fts f
                    JOIN events e ON e.seq = f.rowid
                    WHERE events_fts MATCH ?
                """
                params = [fts_q]
            else:
                sql = """
                    SELECT seq, run, time, kind, agent, target, resource, message,
                           substr(COALESCE(payload, ''), 1, 240) AS snippet
                    FROM events
                    WHERE message LIKE ? OR COALESCE(payload, '') LIKE ? OR run LIKE ?
                """
                like = f"%{q}%"
                params = [like, like, like]
            if agent and agent in ROLES:
                sql += " AND (agent = ? OR target = ?)"
                params.extend([agent, agent])
            sql += " ORDER BY seq DESC LIMIT ?"
            params.append(limit)
            rows = [dict(r) for r in db.execute(sql, params).fetchall()]
        return {"query": q, "engine": "fts5" if self.fts_enabled else "like", "results": rows}

    def run_detail(self, run_id):
        with closing(self.connect()) as db:
            events = [dict(r) for r in db.execute("SELECT * FROM events WHERE run=? ORDER BY seq", (run_id,)).fetchall()]
            if not events:
                return None
            src = db.execute("SELECT source FROM run_sources WHERE run=?", (run_id,)).fetchone()
            rep = db.execute("SELECT report FROM efficiency_reviews WHERE run=?", (run_id,)).fetchone()
        status = "done" if events[-1]["kind"] == "run_finished" else ("failed" if events[-1]["kind"] == "run_failed" else "running")
        report = json.loads(rep["report"]) if rep else (review(events, status, events[-1]["time"], eval_rules=self.eval_rules()) if status != "running" else None)
        return {
            "id": run_id,
            "title": events[0]["message"],
            "source": src["source"] if src else ("Gemini" if run_id.startswith("gemini-") else "ChatGPT" if run_id.startswith("chatgpt-") else "Локальный запуск"),
            "status": status,
            "started": events[0]["time"],
            "events": events,
            "review": report,
        }

    def diff_runs(self, run_a, run_b):
        a = self.run_detail(run_a)
        b = self.run_detail(run_b)
        if not a or not b:
            raise ValueError("Один или оба прогона не найдены в SQLite")
        ma = (a.get("review") or {}).get("metrics") or {}
        mb = (b.get("review") or {}).get("metrics") or {}
        ea = ((a.get("review") or {}).get("evals") or {}).get("score")
        eb = ((b.get("review") or {}).get("evals") or {}).get("score")
        steps_a = [f"{e['kind']}|{e.get('agent') or ''}|{e.get('resource') or ''}|{e['message'][:80]}" for e in a["events"] if e.get("agent") != REVIEWER]
        steps_b = [f"{e['kind']}|{e.get('agent') or ''}|{e.get('resource') or ''}|{e['message'][:80]}" for e in b["events"] if e.get("agent") != REVIEWER]
        divergence = None
        for idx in range(min(len(steps_a), len(steps_b))):
            if steps_a[idx] != steps_b[idx]:
                divergence = idx + 1
                break
        if divergence is None and len(steps_a) != len(steps_b):
            divergence = min(len(steps_a), len(steps_b)) + 1
        def delta(key):
            va, vb = ma.get(key), mb.get(key)
            if va is None or vb is None:
                return None
            return round(float(vb) - float(va), 6)
        return {
            "a": {"id": a["id"], "title": a["title"], "source": a["source"], "status": a["status"], "started": a["started"], "steps": len(steps_a), "eval_score": ea, "metrics": ma},
            "b": {"id": b["id"], "title": b["title"], "source": b["source"], "status": b["status"], "started": b["started"], "steps": len(steps_b), "eval_score": eb, "metrics": mb},
            "delta": {
                "steps": len(steps_b) - len(steps_a),
                "eval_score": (eb - ea) if (ea is not None and eb is not None) else None,
                "cost_usd": delta("cost_usd"),
                "duration_s": delta("duration_s"),
                "input_tokens": delta("input_tokens"),
                "output_tokens": delta("output_tokens"),
                "failures": delta("failures"),
            },
            "divergence_step": divergence,
            "step_a": steps_a[divergence - 1] if divergence and divergence <= len(steps_a) else None,
            "step_b": steps_b[divergence - 1] if divergence and divergence <= len(steps_b) else None,
        }

    def prune_runs(self, days=30, keep=200):
        days = max(1, min(int(days or 30), 3650))
        keep = max(10, min(int(keep or 200), 10000))
        cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat(timespec="milliseconds")
        with closing(self.connect()) as db, db:
            rows = db.execute("""
                SELECT run, max(time) AS last_time, sum(kind IN ('run_finished','run_failed')) AS closed
                FROM events GROUP BY run ORDER BY max(seq) DESC
            """).fetchall()
            to_delete = []
            for idx, r in enumerate(rows):
                if r["closed"] and idx >= keep and r["last_time"] < cutoff:
                    to_delete.append(r["run"])
            for run_id in to_delete:
                db.execute("DELETE FROM events WHERE run=?", (run_id,))
                db.execute("DELETE FROM run_projects WHERE run=?", (run_id,))
                db.execute("DELETE FROM run_sources WHERE run=?", (run_id,))
                db.execute("DELETE FROM efficiency_reviews WHERE run=?", (run_id,))
            if to_delete and self.fts_enabled:
                db.execute("INSERT INTO events_fts(events_fts) VALUES('optimize')")
        return {"deleted_runs": len(to_delete), "days": days, "keep": keep}

    def export_run_html(self, run_id):
        detail = self.run_detail(run_id)
        if not detail:
            return None
        esc = html.escape
        rep = detail.get("review") or {}
        m = rep.get("metrics") or {}
        ev = rep.get("evals") or {}
        rows_html = []
        for e in detail["events"]:
            pl = f"<pre>{esc(e['payload'])}</pre>" if e.get("payload") else ""
            rows_html.append(
                f"<tr><td>{esc(e['time'])}</td><td><b>{esc(e['kind'])}</b></td>"
                f"<td>{esc(e.get('agent') or '—')}{' → ' + esc(e['target']) if e.get('target') else ''}</td>"
                f"<td>{esc(e.get('resource') or '—')}</td><td>{esc(e['message'])}{pl}</td></tr>"
            )
        checks_html = "".join(
            f"<li class='{'ok' if c['passed'] else 'bad'}'>{'✓' if c['passed'] else '✕'} <b>{esc(c['name'])}</b> ({esc(c['severity'])}) — {esc(c['detail'])}</li>"
            for c in (ev.get("checks") or [])
        )
        return f"""<!doctype html><html lang="ru"><head><meta charset="utf-8"><title>J.A.R.V.I.S. Trace · {esc(detail['id'])}</title>
<style>body{{font-family:-apple-system,sans-serif;background:#0d1017;color:#edf0f9;padding:24px;line-height:1.5}}
table{{width:100%;border-collapse:collapse;margin-top:16px}}th,td{{border:1px solid #252e40;padding:8px;text-align:left;vertical-align:top;font-size:13px}}
th{{background:#151a26}}pre{{background:#090b12;padding:8px;border-radius:6px;white-space:pre-wrap;font-size:12px}}
.ok{{color:#7ce6bf}}.bad{{color:#ff9bb3}}.meta{{display:flex;gap:16px;flex-wrap:wrap;margin:12px 0;color:#a0abc1}}</style></head>
<body><h1>{esc(detail['title'])}</h1>
<div class="meta"><span>ID: <code>{esc(detail['id'])}</code></span><span>Источник: {esc(detail['source'])}</span>
<span>Статус: {esc(detail['status'])}</span><span>Eval: {esc(str(ev.get('score', '—')))}%</span>
<span>Стоимость: {esc(str(m.get('cost_usd', '—')))}</span><span>Длительность: {esc(str(m.get('duration_s', '—')))} с</span></div>
<h2>Eval-проверки</h2><ul>{checks_html or '<li>Нет данных</li>'}</ul>
<h2>События ({len(detail['events'])})</h2>
<table><thead><tr><th>Время</th><th>Тип</th><th>Агенты</th><th>Ресурс</th><th>Описание / Payload</th></tr></thead>
<tbody>{''.join(rows_html)}</tbody></table></body></html>"""


    def _upsert_failure(self, db, fingerprint, category, title, detail, severity, stamp, run):
        row = db.execute("SELECT count FROM failure_patterns WHERE fingerprint=?", (fingerprint,)).fetchone()
        if row:
            db.execute("""UPDATE failure_patterns
                          SET count = count + 1, title = ?, detail = ?, severity = ?,
                              resolved = 0, last_seen = ?, last_run = ?
                          WHERE fingerprint = ?""", (title, detail, severity, stamp, run, fingerprint))
        else:
            db.execute("""INSERT INTO failure_patterns
                          (fingerprint, category, title, detail, severity, count, resolved, first_seen, last_seen, last_run)
                          VALUES (?,?,?,?,?,1,0,?,?,?)""",
                       (fingerprint, category, title, detail, severity, stamp, stamp, run))

    def _record_failures(self, db, run, events, report, stamp):
        for check in (report.get("evals") or {}).get("checks") or []:
            if not check.get("passed", True):
                self._upsert_failure(
                    db,
                    f"eval:{check['id']}",
                    "eval",
                    f"Ассерт «{check['name']}»",
                    check.get("detail") or "Проверка не пройдена",
                    check.get("severity") or "P2",
                    stamp,
                    run,
                )
        for ev in events:
            if ev.get("kind") in ("agent_failed", "plugin_failed", "skill_failed"):
                target = ev.get("resource") or ev.get("agent") or "unknown"
                self._upsert_failure(
                    db,
                    f"err:{ev['kind']}:{target}",
                    "runtime",
                    f"Сбой {ev['kind']} ({target})",
                    (ev.get("message") or "Ошибка выполнения")[:220],
                    "P1",
                    ev.get("time") or stamp,
                    run,
                )

    def _backfill_failures(self, db):
        if db.execute("SELECT count(*) FROM failure_patterns").fetchone()[0] > 0:
            return
        rows = db.execute("SELECT run, report FROM efficiency_reviews ORDER BY rowid ASC").fetchall()
        for row in rows:
            try:
                rep = json.loads(row["report"])
            except (TypeError, ValueError):
                continue
            evs = [dict(r) for r in db.execute("SELECT * FROM events WHERE run=? ORDER BY seq", (row["run"],))]
            self._record_failures(db, row["run"], evs, rep, rep.get("generated") or utc())

    def resolve_failure(self, fingerprint):
        if not isinstance(fingerprint, str) or not fingerprint.strip():
            raise ValueError("Укажите идентификатор паттерна сбоя")
        with closing(self.connect()) as db, db:
            db.execute("UPDATE failure_patterns SET resolved = 1 WHERE fingerprint = ?", (fingerprint.strip(),))
        return {"ok": True, "fingerprint": fingerprint.strip()}

    def health_summary(self, all_runs=None):
        runs = all_runs or []
        sessions = [r for r in runs if r.get("session_type") == "session" and (r.get("review") or {}).get("evals")]
        scores = [int(r["review"]["evals"]["score"]) for r in sessions]
        avg_score = round(sum(scores) / len(scores)) if scores else 100
        recent = scores[:5]
        prev = scores[5:10]
        trend = round((sum(recent) / len(recent)) - (sum(prev) / len(prev)), 1) if (recent and prev) else 0.0
        with closing(self.connect()) as db:
            patterns = [dict(r) for r in db.execute("""
                SELECT fingerprint, category, title, detail, severity, count, resolved, first_seen, last_seen, last_run
                FROM failure_patterns
                WHERE resolved = 0
                ORDER BY count DESC, last_seen DESC
                LIMIT 12
            """).fetchall()]
        warnings = []
        for p in patterns:
            if p["count"] >= 2 or p["severity"] == "P1":
                warnings.append({
                    "fingerprint": p["fingerprint"],
                    "severity": p["severity"],
                    "count": p["count"],
                    "title": p["title"],
                    "detail": p["detail"],
                    "last_run": p["last_run"],
                })
        return {
            "score": avg_score,
            "trend": trend,
            "sessions_scored": len(scores),
            "recurring_failures": patterns,
            "preflight_warnings": warnings[:5],
        }

    def _sync_skill_versions(self, db):
        skills_dir = ROOT / ".agents" / "skills"
        current = {}
        if not skills_dir.is_dir():
            return current
        now = utc()
        for skill_md in sorted(skills_dir.glob("*/SKILL.md")):
            name = skill_md.parent.name
            try:
                content = skill_md.read_text(encoding="utf-8")
            except OSError:
                continue
            sha = hashlib.sha256(content.encode("utf-8")).hexdigest()[:12]
            current[name] = sha
            lines = len(content.splitlines())
            db.execute(
                "INSERT OR IGNORE INTO skill_versions (skill, sha256, content, lines, created) VALUES (?,?,?,?,?)",
                (name, sha, content, lines, now),
            )
        return current

    def skill_registry(self, all_runs=None):
        with closing(self.connect()) as db, db:
            current = self._sync_skill_versions(db)
            rows = db.execute("""
                SELECT id, skill, sha256, lines, created
                FROM skill_versions
                ORDER BY skill ASC, id DESC
            """).fetchall()
            linked = db.execute("SELECT run, skill, sha256 FROM run_skills").fetchall()
        run_scores = {}
        for r in (all_runs or []):
            sc = ((r.get("review") or {}).get("evals") or {}).get("score")
            if sc is not None:
                run_scores[r["id"]] = int(sc)
        by_skill = {}
        for r in rows:
            entry = by_skill.setdefault(r["skill"], [])
            entry.append({"id": r["id"], "sha256": r["sha256"], "lines": r["lines"], "created": r["created"]})
        skill_runs = {}
        for link in linked:
            skill_runs.setdefault((link["skill"], link["sha256"]), []).append(link["run"])
        result = []
        for sk in sorted(by_skill):
            revs = by_skill[sk]
            cur_sha = current.get(sk, revs[0]["sha256"])
            cur_runs = skill_runs.get((sk, cur_sha), [])
            cur_scores = [run_scores[rid] for rid in cur_runs if rid in run_scores]
            result.append({
                "skill": sk,
                "current_sha": cur_sha,
                "revisions": len(revs),
                "lines": revs[0]["lines"],
                "updated": revs[0]["created"],
                "linked_runs": len(cur_runs),
                "avg_eval": round(sum(cur_scores) / len(cur_scores)) if cur_scores else None,
                "history": revs[:8],
            })
        return result

    def skill_diff(self, skill, a=None, b=None):
        if not isinstance(skill, str) or not re.fullmatch(r"[a-zA-Z0-9_.-]{1,80}", skill):
            raise ValueError("Укажите корректное имя скилла")
        with closing(self.connect()) as db:
            revs = db.execute(
                "SELECT id, sha256, content, lines, created FROM skill_versions WHERE skill=? ORDER BY id DESC",
                (skill,),
            ).fetchall()
        if not revs:
            raise ValueError("Скилл не найден в реестре версий")
        if len(revs) == 1:
            return {
                "skill": skill,
                "from_sha": revs[0]["sha256"],
                "to_sha": revs[0]["sha256"],
                "has_diff": False,
                "diff": revs[0]["content"][:6000],
            }
        by_sha = {r["sha256"]: r for r in revs}
        rev_b = by_sha.get(b) if b else revs[0]
        rev_a = by_sha.get(a) if a else revs[1]
        if not rev_a or not rev_b:
            raise ValueError("Указанная ревизия не найдена")
        diff_lines = list(difflib.unified_diff(
            rev_a["content"].splitlines(),
            rev_b["content"].splitlines(),
            fromfile=f"{skill}@{rev_a['sha256']}",
            tofile=f"{skill}@{rev_b['sha256']}",
            lineterm="",
        ))
        return {
            "skill": skill,
            "from_sha": rev_a["sha256"],
            "to_sha": rev_b["sha256"],
            "has_diff": bool(diff_lines),
            "diff": "\n".join(diff_lines) if diff_lines else "Изменений между выбранными ревизиями нет.",
        }


    def get_settings(self):
        defaults = {"macos_notifications": True, "notify_on_done": False, "notify_on_p1": True}
        with closing(self.connect()) as db:
            for row in db.execute("SELECT key, value FROM settings"):
                try:
                    defaults[row["key"]] = json.loads(row["value"])
                except (TypeError, ValueError):
                    pass
        return defaults

    def save_settings(self, data):
        if not isinstance(data, dict):
            raise ValueError("Ожидается объект настроек")
        allowed = ("macos_notifications", "notify_on_done", "notify_on_p1")
        now = utc()
        with closing(self.connect()) as db, db:
            for k, v in data.items():
                if k not in allowed or type(v) is not bool:
                    raise ValueError(f"Недопустимая настройка: {k}")
                db.execute("INSERT OR REPLACE INTO settings VALUES (?,?,?)", (k, json.dumps(v), now))
        return self.get_settings()

    def _notify_run_result(self, db, run, kind, report):
        cfg = {"macos_notifications": True, "notify_on_done": False, "notify_on_p1": True}
        for row in db.execute("SELECT key, value FROM settings"):
            try:
                cfg[row["key"]] = json.loads(row["value"])
            except (TypeError, ValueError):
                pass
        if not cfg.get("macos_notifications", True):
            return
        evals = (report or {}).get("evals") or {}
        p1_fails = [c for c in (evals.get("checks") or []) if not c.get("passed") and c.get("severity") == "P1"]
        should_notify = (kind == "run_failed") or (bool(p1_fails) and cfg.get("notify_on_p1", True)) or cfg.get("notify_on_done", False)
        if not should_notify:
            return
        title = "J.A.R.V.I.S. Control"
        if kind == "run_failed":
            msg = f"Сбой прогона {run}"
        elif p1_fails:
            msg = f"P1 в {run}: {p1_fails[0]['name']} (Eval {evals.get('score', '?')}%)"
        else:
            msg = f"Завершён {run} · Eval {evals.get('score', '?')}%"
        safe_title = title.replace('"', "'")
        safe_msg = msg.replace('"', "'")[:180]
        try:
            subprocess.Popen(
                ["osascript", "-e", f'display notification "{safe_msg}" with title "{safe_title}"'],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except OSError:
            pass

    def build_handoff_packet(self, run_id, write_latest=False):
        detail = self.run_detail(run_id)
        if not detail:
            raise ValueError("Прогон не найден")
        rep = detail.get("review") or {}
        m = rep.get("metrics") or {}
        ev = rep.get("evals") or {}
        finish_ev = next((e for e in reversed(detail["events"]) if e["kind"] in ("run_finished", "run_failed")), None)
        handoffs = [e for e in detail["events"] if e["kind"] == "handoff" and e.get("target") != REVIEWER]
        failures = [e for e in detail["events"] if e["kind"].endswith("_failed")]
        roles = sorted({e["agent"] for e in detail["events"] if e.get("agent") and e["agent"] != REVIEWER})
        lines = [
            f"# Cross-AI Handoff Packet · {detail['title']}",
            f"- **Run ID**: `{detail['id']}`",
            f"- **Источник**: {detail['source']} · **Статус**: {detail['status']} · **Eval**: {ev.get('score', '—')}%",
            f"- **Роли**: {', '.join(roles) if roles else '—'} · **Модель**: {m.get('model') or '—'} · **Стоимость**: {m.get('cost_usd') if m.get('cost_usd') is not None else '—'}",
            "",
            "## Что сделано и обновлено",
        ]
        if finish_ev and finish_ev.get("payload"):
            lines.append(finish_ev["payload"].strip())
        else:
            done_items = [e for e in detail["events"] if e["kind"] in ("agent_finished", "run_finished") and e.get("agent") != REVIEWER]
            for item in done_items[-6:]:
                who = f"{item['agent']}: " if item.get("agent") else ""
                lines.append(f"- {who}{item['message']}")
        if failures:
            lines.append("")
            lines.append("## Зафиксированные сбои / тупики (не повторять)")
            for f_ev in failures[-5:]:
                lines.append(f"- [{f_ev['kind']}] {f_ev.get('resource') or f_ev.get('agent') or 'system'}: {f_ev['message']}")
        if handoffs:
            lines.append("")
            lines.append("## Последние передачи между ролями")
            for h in handoffs[-3:]:
                lines.append(f"- {h.get('agent')} → {h.get('target')}: {h['message']}")
        lines.extend([
            "",
            "## Инструкция следующему ИИ",
            "Продолжи работу без повторного расспроса по уже закрытым пунктам выше. Проверь актуальные файлы в `J.A.R.V.I.S/` и `Obsidian-RAM/` перед изменениями.",
        ])
        packet = "\n".join(lines)
        latest_written = False
        if write_latest:
            from ram_writer import save
            # RAM receives only compact, redacted journal metadata, not full handoff payloads.
            compact = "\n".join(f"- {redact_secrets(e['message'])}" for e in detail["events"]
                                if e["kind"] in ("agent_finished", "run_finished", "run_failed") and e.get("agent") != REVIEWER)
            summary = compact[-10000:] or "Нет завершённых этапов."
            snapshot_id = run_id[:80] + "-" + hashlib.sha256(summary.encode()).hexdigest()[:12]
            save(snapshot_id, summary, kind="handoff")
            latest_written = True
        return {"run": detail["id"], "title": detail["title"], "markdown": packet, "latest_written": latest_written}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _mask_path(self, raw_path):
        return re.sub(r"(/mcp/)[^/?#]+", r"\1<redacted>", raw_path)

    def _log_remote(self, status, extra=""):
        if self.valid_host():
            return
        try:
            log_path = ROOT / ".jarvis-control" / "mcp_debug.log"
            hdrs = {
                k: self.headers.get(k)
                for k in ("Accept", "Content-Type", "Transfer-Encoding", "Content-Length",
                          "Mcp-Session-Id", "MCP-Protocol-Version", "User-Agent")
                if self.headers.get(k) is not None
            }
            line = f"{utc()} | {self.command} {self._mask_path(self.path)} -> {status} | {json.dumps(hdrs, ensure_ascii=False)}"
            if extra:
                line += f" | {extra}"
            with log_path.open("a", encoding="utf-8") as fh:
                fh.write(line + "\n")
        except Exception:
            pass

    def _read_body(self, max_bytes=65_536):
        te = (self.headers.get("Transfer-Encoding") or "").lower()
        if "chunked" in te:
            chunks = bytearray()
            while True:
                size_line = self.rfile.readline(64)
                if not size_line:
                    break
                size_str = size_line.split(b";", 1)[0].strip()
                if not size_str:
                    continue
                chunk_size = int(size_str, 16)
                if chunk_size == 0:
                    while True:
                        trailer = self.rfile.readline(1024)
                        if not trailer or trailer in (b"\r\n", b"\n"):
                            break
                    break
                if len(chunks) + chunk_size > max_bytes:
                    raise ValueError("Недопустимый размер запроса")
                chunks.extend(self.rfile.read(chunk_size))
                crlf = self.rfile.read(2)
                if crlf not in (b"\r\n", b"\n", b""):
                    pass
            if not chunks:
                raise ValueError("Пустое тело запроса")
            return bytes(chunks)
        size = int(self.headers.get("Content-Length", "0"))
        if not 0 < size <= max_bytes:
            raise ValueError("Недопустимый размер запроса")
        return self.rfile.read(size)

    def reply(self, status, body, kind="application/json; charset=utf-8"):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self'; frame-ancestors 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(body)

    def json(self, status, data):
        self._log_remote(int(status))
        self.reply(status, json.dumps(data, ensure_ascii=False).encode())

    def valid_host(self):
        port = self.server.server_port
        return self.headers.get("Host") in (f"127.0.0.1:{port}", f"localhost:{port}")

    def valid_remote(self):
        bridge = getattr(self.server, "bridge", None)
        return bool(bridge and bridge.verify_bearer(self.headers.get("Authorization")))

    def do_OPTIONS(self):
        parsed = urlsplit(self.path)
        if parsed.path == "/mcp" or parsed.path.startswith("/mcp/") or parsed.path.startswith("/api/remote/") or parsed.path.startswith("/.well-known/"):
            self._log_remote(204)
            self.send_response(HTTPStatus.NO_CONTENT)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type, Accept, Mcp-Session-Id, MCP-Protocol-Version")
            self.send_header("Access-Control-Expose-Headers", "Mcp-Session-Id")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, DELETE, HEAD, OPTIONS")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        self._log_remote(403)
        self.send_response(HTTPStatus.FORBIDDEN)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_HEAD(self):
        parsed = urlsplit(self.path)
        if parsed.path.startswith("/.well-known/"):
            self._log_remote(404)
            self.send_response(HTTPStatus.NOT_FOUND)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if parsed.path == "/mcp" or parsed.path.startswith("/mcp/"):
            self._log_remote(405)
            self.send_response(HTTPStatus.METHOD_NOT_ALLOWED)
            self.send_header("Allow", "POST, DELETE, OPTIONS")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        self._log_remote(403)
        self.send_response(HTTPStatus.FORBIDDEN)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_DELETE(self):
        parsed = urlsplit(self.path)
        if parsed.path == "/mcp" or parsed.path.startswith("/mcp/"):
            self._log_remote(200)
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        self._log_remote(405)
        self.send_response(HTTPStatus.METHOD_NOT_ALLOWED)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):
        parsed = urlsplit(self.path)
        path_only = parsed.path
        qs = parse_qs(parsed.query)
        if path_only.startswith("/.well-known/"):
            return self.json(HTTPStatus.NOT_FOUND, {"error": "Not found"})
        if path_only == "/mcp" or path_only.startswith("/mcp/"):
            bridge = getattr(self.server, "bridge", None)
            path_tok = path_only[5:].strip("/") if path_only.startswith("/mcp/") else None
            if not (self.valid_host() or self.valid_remote() or (bridge and bridge.verify_token(path_tok))):
                return self.json(HTTPStatus.UNAUTHORIZED, {"error": "Требуется токен доступа"})
            # Per MCP Streamable HTTP spec: return 405 if server does not offer SSE stream on GET
            self._log_remote(405, "GET /mcp -> 405")
            self.send_response(HTTPStatus.METHOD_NOT_ALLOWED)
            self.send_header("Allow", "POST, DELETE, OPTIONS")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if path_only.startswith("/api/remote/"):
            if not (self.valid_host() or self.valid_remote()):
                return self.json(HTTPStatus.UNAUTHORIZED, {"error": "Требуется Bearer-токен или локальный доступ"})
            bridge = getattr(self.server, "bridge", None)
            if not bridge:
                return self.json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "Remote Bridge не инициализирован"})
            if path_only == "/api/remote/info":
                return self.json(HTTPStatus.OK, bridge.info())
            if path_only == "/api/remote/tasks":
                limit = int(qs.get("limit", ["25"])[0] or 25)
                return self.json(HTTPStatus.OK, {"tasks": bridge.list_tasks(limit=limit)})
            if path_only.startswith("/api/remote/tasks/"):
                tid = path_only.rsplit("/", 1)[-1]
                task = bridge.get_task(tid)
                return self.json(HTTPStatus.OK if task else HTTPStatus.NOT_FOUND, task or {"error": "Задача не найдена"})
            return self.json(HTTPStatus.NOT_FOUND, {"error": "Эндпоинт Remote Bridge не найден"})
        if not self.valid_host():
            return self.json(HTTPStatus.FORBIDDEN, {"error": "Разрешён только локальный адрес"})
        if path_only == "/api/project-checklist":
            try:return self.json(200,project_checklist.Store(ROOT / ".jarvis-control").view(qs.get("project_id",[""])[0]))
            except ValueError as e:return self.json(400,{"error":str(e)})
            except (OSError,sqlite3.Error):return self.json(503,{"error":"Локальный чек-лист недоступен"})
        if path_only == "/api/project-workspace/context":
            try:
                pid=qs.get("project_id",[""])[0];bundle=project_bundle.load(pid);bundle["features"]=project_checklist.feature_flags(ROOT / ".jarvis-control",pid);return self.json(200,bundle)
            except FileNotFoundError:return self.json(404,{"error":"Срез проекта пока не заполнен"})
            except (OSError,ValueError):return self.json(503,{"error":"Срез проекта недоступен"})
        if path_only.startswith("/api/project-workspace/assets/"):
            try:
                parts=path_only.split("/");
                if len(parts)!=6:return self.json(404,{"error":"Не найдено"})
                return self.reply(200,project_bundle.asset(parts[4],parts[5]),"image/png")
            except (OSError,ValueError):return self.json(404,{"error":"Превью недоступно"})
        if path_only == "/api/artifacts/drive-status":
            try:return self.json(200,drive_oauth.status(ROOT / ".jarvis-control"))
            except (OSError,ValueError):return self.json(503,{"error":"Статус Drive недоступен"})
        if path_only in ("/api/artifacts","/api/artifacts/file"):
            try:
                service=artifact_export.ArtifactService(ROOT / ".jarvis-control")
                scope=qs.get("scope",[""])[0]
                if path_only.endswith("/file"):
                    raw,mime,name=service.download(scope,qs.get("id",[""])[0])
                    self.send_response(200);self.send_header("Content-Type",mime);self.send_header("Content-Disposition",'attachment; filename="'+name+'"');self.send_header("Cache-Control","no-store");self.send_header("X-Content-Type-Options","nosniff");self.send_header("Content-Length",str(len(raw)));self.end_headers();self.wfile.write(raw);return
                return self.json(200,{"artifacts":service.view(scope)})
            except (KeyError,ValueError,TypeError):return self.json(400,{"error":"Файл проекта недоступен"})
            except (OSError,sqlite3.Error):return self.json(503,{"error":"Хранилище файлов недоступно"})

        if path_only == "/api/project-intake/workflow":
            try:
                service=project_intake_runner.IntakeService(ROOT / ".jarvis-control" / "intake.sqlite", ROOT / ".jarvis-control" / "intake-queue.sqlite")
                return self.json(200,service.workflow_info())
            except (OSError,ValueError,sqlite3.Error):return self.json(503,{"error":"Маршрут ролей недоступен"})

        if path_only == "/api/project-intake":
            try:
                service=project_intake_runner.IntakeService(ROOT / ".jarvis-control" / "intake.sqlite", ROOT / ".jarvis-control" / "intake-queue.sqlite")
                run_id=qs.get("id",[""])[0]
                if run_id:
                    v=service.view(run_id);v["publication"]=intake_publish.status(ROOT / ".jarvis-control",run_id,v.get("approved_result"));return self.json(200,{"run":v})
                return self.json(200,{"runs":service.list()})
            except (ValueError,KeyError,TypeError):return self.json(400,{"error":"Черновик проекта не найден"})
            except (OSError,sqlite3.Error):return self.json(503,{"error":"Локальное создание проекта недоступно"})

        if path_only == "/api/recovery-u":
            from recovery_u import read_status
            return self.json(200,read_status(ROOT / ".jarvis-control"))

        if path_only == "/api/system/topology":
            try:return self.json(200,system_topology.snapshot(ROOT / ".jarvis-control",ff=ff_control.snapshot,chrome=lambda:chrome_cdp.request({"op":"status"}),dify=dify_local_status))
            except (OSError,ValueError,sqlite3.Error):return self.json(503,{"error":"Диагностика системы недоступна"})
        if path_only == "/api/harness":
            try:
                state=harness_recovery.snapshot(ROOT / ".jarvis-control");state["routing"]=route_policy.Routes(ROOT / ".jarvis-control").metrics();return self.json(200,state)
            except (OSError,ValueError,sqlite3.Error):return self.json(503,{"error":"Очереди недоступны"})
        if path_only == "/api/gateway":
            try:
                import urllib.request
                g=gateway_live.Gateway(ROOT / ".jarvis-control");v=g.info()
                try:
                    with urllib.request.urlopen("http://127.0.0.1:8766/health",timeout=1) as r:v["online"]=json.load(r).get("mode")=="local-subscription-agent-gateway"
                except Exception:v["online"]=False
                return self.json(200,v)
            except (ValueError,OSError,sqlite3.Error):return self.json(503,{"error":"Gateway недоступен"})

        if path_only == "/api/watch":
            try:return self.json(200,watch_runtime.WatchStore(ROOT / ".jarvis-control" / "watch.sqlite").status(include_history=True))
            except (OSError,ValueError,sqlite3.Error):return self.json(503,{"error":"Watch недоступен"})

        if path_only == "/api/project-change":
            try:return self.json(200,project_change.targets(ROOT / ".jarvis-control",qs.get("project_id",[""])[0]))
            except (ValueError,OSError,sqlite3.Error):return self.json(400,{"error":"Источники проекта не подтверждены"})

        if path_only == "/api/friday-offline":
            try:return self.json(200,offline_project.Offline(ROOT / ".jarvis-control").view(qs.get("project_id",[""])[0]))
            except (OSError,ValueError,sqlite3.Error):return self.json(503,{"error":"Локальная Пятница недоступна"})

        if path_only == "/api/project-chat":
            try:
                service=project_chat.ProjectChat(ROOT / ".jarvis-control" / "pm-decisions.sqlite",ROOT / ".jarvis-control" / "project-chat-queue.sqlite")
                pid=qs.get("project_id",[""])[0]
                cloud=cloud_project_ops.CloudOps(ROOT / ".jarvis-control" / "cloud-project-ops.sqlite")
                messages=service.view(pid)+cloud.view(pid);other={}
                if qs.get("mode",[""])[0]=="auto":
                    other=offline_project.Offline(ROOT / ".jarvis-control").view(pid);messages+=other.get("messages",[])
                messages=sorted(messages,key=lambda m:m["created"])[-30:]
                return self.json(200,{"messages":messages,**{k:v for k,v in other.items() if k!="messages"}})
            except (OSError,ValueError,sqlite3.Error):return self.json(503,{"error":"Обсуждение недоступно"})
        if path_only in ("/api/storyboards","/api/storyboards/get"):
            try:
                project_id=qs.get("project_id",[""])[0]; workspace_decisions.DecisionStore(ROOT / ".jarvis-control" / "pm-decisions.sqlite")
                store=storyboard.Storyboards(ROOT / ".jarvis-control" / "pm-decisions.sqlite")
                if path_only.endswith("/get"):
                    draft=store.get(qs.get("id",[""])[0]);
                    if draft["project_id"]!=project_id:return self.json(404,{"error":"Черновик не найден в проекте"})
                    return self.json(200,{"draft":draft})
                return self.json(200,{"storyboards":store.list(project_id)})
            except (KeyError,ValueError,TypeError):return self.json(400,{"error":"Черновик недоступен"})
            except (OSError,sqlite3.Error):return self.json(503,{"error":"Хранилище презентаций недоступно"})
        if path_only == "/api/decisions":
            try:
                return self.json(200, {"decisions":workspace_decisions.DecisionStore(ROOT / ".jarvis-control" / "pm-decisions.sqlite").list()})
            except (OSError, ValueError, sqlite3.Error):
                return self.json(503, {"error":"Центр решений недоступен"})
        if path_only == "/api/setup/status":
            return self.json(HTTPStatus.OK, setup_status.snapshot(root=ROOT / ".jarvis-control"))
        if path_only == "/api/dify/status":
            return self.json(HTTPStatus.OK, dify_local_status())
        if path_only == "/api/telegram/workspace":
            return self.json(HTTPStatus.OK, telegram_workspace.status(self.server.journal.collector))
        if path_only == "/api/chrome":
            return self.json(200,chrome_cdp.request({"op":"status"}))
        if path_only == "/api/devices":
            return self.json(200,dict(nodes=devices.inventory(ff_control),local=ff_control.snapshot))
        if path_only == "/api/freefall": return self.json(200,ff_control.snapshot)
        if path_only == "/api/projects/discussions":
            try:
                return self.json(200, portfolio_discussions.read())
            except (OSError, ValueError):
                return self.json(503, {"error": "Обсуждения недоступны"})
        if path_only == "/api/projects/preferences":
            try:
                return self.json(200, portfolio_preferences.read())
            except (OSError, ValueError):
                return self.json(503, {"error": "Настройки недоступны"})
        if path_only == "/api/projects":
            try:
                portfolio = project_portfolio.read()
                return self.json(HTTPStatus.OK, portfolio)
            except (OSError, ValueError):
                return self.json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "Снимок Реестра недоступен"})
        static = {"/jarvis_sphere3d.js": ("jarvis_sphere3d.js","text/javascript"), "/jarvis_sphere3d.css": ("jarvis_sphere3d.css","text/css"), "/project_checklist_ui.js": ("project_checklist_ui.js","text/javascript"), "/project_checklist_ui.css": ("project_checklist_ui.css","text/css"), "/jarvis_orbit.js": ("jarvis_orbit.js","text/javascript"), "/jarvis_orbit.css": ("jarvis_orbit.css","text/css"), "/jarvis_hud.css": ("jarvis_hud.css","text/css"), "/role_workflow_ui.js": ("role_workflow_ui.js","text/javascript"), "/system_topology_ui.js": ("system_topology_ui.js","text/javascript"), "/system_topology.css": ("system_topology.css","text/css"), "/setup": ("setup.html", "text/html"), "/setup/": ("setup.html", "text/html"), "/harness_ui.js": ("harness_ui.js", "text/javascript"), "/harness_ui.css": ("harness_ui.css", "text/css"), "/gateway_ui.js": ("gateway_ui.js", "text/javascript"), "/gateway_ui.css": ("gateway_ui.css", "text/css"), "/watch_ui.js": ("watch_ui.js", "text/javascript"), "/watch_ui.css": ("watch_ui.css", "text/css"), "/artifact_ui.js": ("artifact_ui.js", "text/javascript"), "/artifact_ui.css": ("artifact_ui.css", "text/css"), "/project_intake_ui.js": ("project_intake_ui.js", "text/javascript"), "/project_intake_ui.css": ("project_intake_ui.css", "text/css"), "/project_bundle_ui.js": ("project_bundle_ui.js", "text/javascript"), "/project_bundle_ui.css": ("project_bundle_ui.css", "text/css"), "/project_chat_ui.js": ("project_chat_ui.js", "text/javascript"), "/project_chat_ui.css": ("project_chat_ui.css", "text/css"), "/storyboard_ui.js": ("storyboard_ui.js", "text/javascript"), "/storyboard_ui.css": ("storyboard_ui.css", "text/css"), "/decision_center.js": ("decision_center.js", "text/javascript"), "/decision_center.css": ("decision_center.css", "text/css"), "/project_workspace_ui.js": ("project_workspace_ui.js", "text/javascript"), "/project_workspace_ui.css": ("project_workspace_ui.css", "text/css"), "/setup_wizard.js": ("setup_wizard.js", "text/javascript"), "/setup_wizard.css": ("setup_wizard.css", "text/css"), "/setup_wizard_host.js": ("setup_wizard_host.js", "text/javascript"), "/projects.js": ("projects.js", "text/javascript"), "/theme.css": ("theme.css", "text/css"), "/shell.js": ("shell.js", "text/javascript"), "/chrome-panel.js": ("chrome-panel.js","text/javascript"),"/ff.js": ("ff.js","text/javascript"),"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
                  "/style.css": ("style.css", "text/css"), "/workflow.js": ("workflow.js", "text/javascript")}
        if path_only == "/api/state":
            self.json(HTTPStatus.OK, self.server.journal.snapshot())
        elif path_only == "/api/settings":
            self.json(HTTPStatus.OK, self.server.journal.get_settings())
        elif path_only == "/api/cost-advisor":
            snap = self.server.journal.snapshot()
            self.json(HTTPStatus.OK, snap["cost_advisor"])
        elif path_only.startswith("/api/handoff/"):
            run_id = path_only.rsplit("/", 1)[-1]
            if not re.fullmatch(r"[a-zA-Z0-9_-]{1,100}", run_id):
                return self.json(HTTPStatus.BAD_REQUEST, {"error": "Некорректный ID прогона"})
            write_latest = False  # GET is read-only; use POST for memory writes.
            try:
                self.json(HTTPStatus.OK, self.server.journal.build_handoff_packet(run_id, write_latest=write_latest))
            except ValueError as exc:
                self.json(HTTPStatus.NOT_FOUND, {"error": str(exc)})
            except OSError as exc:
                self.json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": str(exc), "latest_written": False})
        elif path_only == "/api/health":
            snap = self.server.journal.snapshot()
            self.json(HTTPStatus.OK, snap["health"])
        elif path_only == "/api/skills/versions":
            self.json(HTTPStatus.OK, {"skills": self.server.journal.skill_registry()})
        elif path_only == "/api/skills/diff":
            sk = qs.get("skill", [""])[0]
            a = qs.get("a", [None])[0]
            b = qs.get("b", [None])[0]
            try:
                self.json(HTTPStatus.OK, self.server.journal.skill_diff(sk, a=a, b=b))
            except ValueError as exc:
                self.json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
        elif path_only == "/api/search":
            q = qs.get("q", [""])[0]
            agent = qs.get("agent", [None])[0]
            limit = qs.get("limit", ["30"])[0]
            self.json(HTTPStatus.OK, self.server.journal.search_events(q, agent=agent, limit=limit))
        elif path_only == "/api/diff":
            run_a = qs.get("a", [""])[0]
            run_b = qs.get("b", [""])[0]
            try:
                self.json(HTTPStatus.OK, self.server.journal.diff_runs(run_a, run_b))
            except ValueError as exc:
                self.json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
        elif path_only.startswith("/api/export/"):
            run_id = path_only.rsplit("/", 1)[-1]
            if not re.fullmatch(r"[a-zA-Z0-9_-]{1,100}", run_id):
                return self.json(HTTPStatus.BAD_REQUEST, {"error": "Некорректный ID прогона"})
            doc = self.server.journal.export_run_html(run_id)
            if not doc:
                return self.json(HTTPStatus.NOT_FOUND, {"error": "Прогон не найден"})
            body = doc.encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Disposition", f'attachment; filename="jarvis-trace-{run_id}.html"')
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
        elif path_only == "/api/workflows/demo-project":
            self.json(HTTPStatus.OK, self.server.journal.workflow())
        elif path_only.startswith("/api/playbook/") and path_only.rsplit("/", 1)[-1] in ROLES:
            role = path_only.rsplit("/", 1)[-1]
            if role == REVIEWER:
                return self.json(HTTPStatus.OK, {"text": TASK + "\nАвтоматическая локальная оценка по событиям и фактическим метрикам; предложения требуют решения владельца."})
            skill_folder = "jarvis-control-keeper" if role == "keeper" else ("jarvis-" + role)
            path = ROOT / ".agents" / "skills" / skill_folder / "SKILL.md"
            if not path.is_file():
                path = ROOT / "agents" / "skills" / "roles.md"
            self.json(HTTPStatus.OK, {"text": path.read_text()})
        elif path_only in static:
            path, kind = static[path_only]
            self.reply(HTTPStatus.OK, (HERE / path).read_bytes(), kind + "; charset=utf-8")
        else:
            self.json(HTTPStatus.NOT_FOUND, {"error": "Страница не найдена"})

    def do_POST(self):
        parsed = urlsplit(self.path)
        path_only = parsed.path
        qs = parse_qs(parsed.query)
        if path_only == "/mcp" or path_only.startswith("/mcp/") or path_only.startswith("/api/remote/"):
            bridge = getattr(self.server, "bridge", None)
            path_tok = path_only[5:].strip("/") if path_only.startswith("/mcp/") else None
            is_local = self.valid_host()
            is_authed = self.valid_remote() or bool(bridge and bridge.verify_token(path_tok))
            if not (is_local or is_authed):
                return self.json(HTTPStatus.UNAUTHORIZED, {"error": "Требуется Bearer-токен или локальный доступ"})
            if not bridge:
                return self.json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "Remote Bridge не инициализирован"})
            try:
                raw_body = self._read_body(65_536)
                data = json.loads(raw_body)
                if path_only == "/mcp" or path_only.startswith("/mcp/"):
                    is_init = False
                    if isinstance(data, list):
                        results = []
                        for item in data:
                            if isinstance(item, dict):
                                if item.get("method") == "initialize":
                                    is_init = True
                                r = bridge.handle_mcp(item)
                                if r is not None:
                                    results.append(r)
                        resp = results if results else None
                        method_label = "batch(" + ",".join(str(x.get("method")) for x in data if isinstance(x, dict)) + ")"
                    else:
                        method_label = str(data.get("method") or "")
                        is_init = method_label == "initialize"
                        resp = bridge.handle_mcp(data)
                    if resp is None:
                        self._log_remote(202, f"rpc={method_label}")
                        self.send_response(HTTPStatus.ACCEPTED)
                        self.send_header("Content-Length", "0")
                        self.send_header("Access-Control-Allow-Origin", "*")
                        self.end_headers()
                        return
                    accept = (self.headers.get("Accept") or "").lower()
                    if "text/event-stream" in accept and "application/json" not in accept:
                        sse_payload = f"event: message\ndata: {json.dumps(resp, ensure_ascii=False)}\n\n".encode("utf-8")
                        self._log_remote(200, f"rpc={method_label} sse")
                        self.send_response(HTTPStatus.OK)
                        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                        self.send_header("Content-Length", str(len(sse_payload)))
                        self.send_header("Cache-Control", "no-store")
                        self.send_header("Access-Control-Allow-Origin", "*")
                        self.send_header("Access-Control-Expose-Headers", "Mcp-Session-Id")
                        if is_init:
                            self.send_header("Mcp-Session-Id", uuid.uuid4().hex)
                        self.end_headers()
                        self.wfile.write(sse_payload)
                        return
                    body = json.dumps(resp, ensure_ascii=False).encode("utf-8")
                    self._log_remote(200, f"rpc={method_label}")
                    self.send_response(HTTPStatus.OK)
                    self.send_header("Content-Type", "application/json; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.send_header("Access-Control-Allow-Origin", "*")
                    self.send_header("Access-Control-Expose-Headers", "Mcp-Session-Id")
                    if is_init:
                        self.send_header("Mcp-Session-Id", uuid.uuid4().hex)
                    self.end_headers()
                    self.wfile.write(body)
                    return
                if path_only == "/api/remote/tasks":
                    wait = qs.get("wait", ["0"])[0] in ("1", "true", "yes") or bool(data.get("wait"))
                    task = bridge.submit_task(data, wait=wait)
                    return self.json(HTTPStatus.CREATED, task)
                if path_only.startswith("/api/remote/tasks/") and path_only.endswith("/approve"):
                    if not is_local:
                        return self.json(HTTPStatus.FORBIDDEN, {"error": "Подтверждение опасных команд доступно только с локального Mac"})
                    tid = path_only.split("/")[-2]
                    return self.json(HTTPStatus.OK, bridge.approve_task(tid))
                if path_only.startswith("/api/remote/tasks/") and path_only.endswith("/reject"):
                    tid = path_only.split("/")[-2]
                    return self.json(HTTPStatus.OK, bridge.reject_task(tid))
                return self.json(HTTPStatus.NOT_FOUND, {"error": "Эндпоинт Remote Bridge не найден"})
            except ValueError as exc:
                self._log_remote(400, f"err={exc}")
                return self.json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            except sqlite3.Error:
                return self.json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "Локальный журнал недоступен"})

        origin = self.headers.get("Origin")
        if (not self.valid_host() or origin not in (None, "http://" + self.headers.get("Host", ""))
                or self.headers.get_content_type() != "application/json"):
            return self.json(HTTPStatus.FORBIDDEN, {"error": "Операция доступна с локального адреса"})
        try:
            raw_body = self._read_body(65_536)
            data = json.loads(raw_body)
            if path_only == "/api/recovery-u/action":
                import recovery_u
                if not origin:return self.json(403,{"error":"Нужно локальное действие"})
                try:return self.json(202,recovery_u.queue_request(ROOT / ".jarvis-control",data))
                except recovery_u.RequestConflict as e:return self.json(409,{"error":str(e)})
                except (ValueError,TypeError):return self.json(400,{"error":"Некорректное действие U"})
                except (OSError,sqlite3.Error):return self.json(503,{"error":"Локальный журнал U недоступен"})
            if path_only == "/api/project-checklist":
                if not origin:return self.json(403,{"error":"Нужно локальное действие"})
                try:return self.json(200,project_checklist.Store(ROOT / ".jarvis-control").apply(data))
                except project_checklist.Conflict as e:return self.json(409,{"error":str(e)})
                except ValueError as e:return self.json(400,{"error":str(e)})
                except (OSError,sqlite3.Error):return self.json(503,{"error":"Локальный чек-лист недоступен"})
            if path_only == "/api/project-local-source":
                if not origin or not isinstance(data,dict) or set(data)!={"project_id"}:return self.json(403,{"error":"Нужно локальное действие"})
                try:
                    from source_read_oauth import fetch_passport
                    portfolio=json.loads((ROOT / ".jarvis-control" / "project-portfolio.json").read_text(encoding="utf-8"))
                    result=fetch_passport(ROOT / ".jarvis-control",portfolio,data["project_id"])
                    return self.json(200,result)
                except Exception:return self.json(503,{"error":"Паспорт недоступен: проверьте отдельное разрешение Google Docs."})
            if path_only == "/api/system/source-check":
                if not origin or not isinstance(data,dict) or set(data)-{"kind","project_id"} or data.get("kind") not in ("sheets","docs"):return self.json(400,{"error":"Выберите локальный источник"})
                if data["kind"]=="docs" and not re.fullmatch(r"[0-9]{1,4}",str(data.get("project_id",""))):return self.json(400,{"error":"Укажите проект"})
                return self.json(200,system_topology.source_check(ROOT / ".jarvis-control",data["kind"],data.get("project_id")))
            if path_only == "/api/system/limits":
                if not origin or data!={}:return self.json(403,{"error":"Нужно локальное действие"})
                return self.json(200,system_topology.check_limits())
            if path_only == "/api/setup/action":
                if not origin or not isinstance(data,dict) or set(data)!={"command"}:return self.json(403,{"error":"Нужно локальное действие"})
                try:return self.json(200,setup_status.action(ROOT / ".jarvis-control",data["command"]))
                except (ValueError,OSError,sqlite3.Error,subprocess.TimeoutExpired) as e:return self.json(400,{"error":str(e) if isinstance(e,ValueError) else "Не удалось изменить сервисы"})
            if path_only in ("/api/artifacts/drive-connect","/api/artifacts/drive-check"):
                if not origin or not isinstance(data,dict):return self.json(403,{"error":"Нужно локальное действие"})
                try:return self.json(200,drive_oauth.start(ROOT / ".jarvis-control",data.get("client")) if path_only.endswith("connect") else drive_oauth.check(ROOT / ".jarvis-control"))
                except (ValueError,OSError) as e:return self.json(400,{"error":str(e)})
            if path_only == "/api/artifacts/dot-publish":
                if not origin or not isinstance(data,dict):return self.json(403,{"error":"Нужно локальное действие"})
                try:return self.json(202,{"artifact":dot_artifact.queue(ROOT / ".jarvis-control",data.get("scope"),data.get("id"))})
                except (ValueError,TypeError,KeyError) as e:return self.json(400,{"error":str(e)})
                except (OSError,sqlite3.Error):return self.json(503,{"error":"Очередь сохранения недоступна"})
            if path_only in ("/api/artifacts/storyboard","/api/artifacts/intake","/api/artifacts/publish","/api/artifacts/check","/api/artifacts/resume"):
                if not origin or not isinstance(data,dict):return self.json(403,{"error":"Нужно локальное действие"})
                try:
                    service=artifact_export.ArtifactService(ROOT / ".jarvis-control")
                    if path_only.endswith("/storyboard"):
                        result=service.storyboard(data.get("project_id"),data.get("id"),data.get("revision"),data.get("selected"));service.kick()
                    elif path_only.endswith("/intake"):
                        result=service.intake(data.get("id"),data.get("result_digest"),data.get("kind"));service.kick()
                    elif path_only.endswith("/resume"):
                        result=service.view(data.get("scope"),data.get("id"));service.kick()
                    else:result=service.publish(data.get("scope"),data.get("id"),path_only.endswith("/check"))
                    return self.json(200,{"artifact":result})
                except (ValueError,TypeError,KeyError) as e:return self.json(400,{"error":str(e)})
                except (OSError,sqlite3.Error):return self.json(503,{"error":"Хранилище файлов недоступно"})

            if path_only == "/api/project-intake/workflow/save":
                if not origin or not isinstance(data,dict):return self.json(403,{"error":"Нужно локальное действие"})
                if set(data)!={"version","digest","handoff","focus"}:return self.json(400,{"error":"Проверьте настройки маршрута"})
                try:
                    service=project_intake_runner.IntakeService(ROOT / ".jarvis-control" / "intake.sqlite", ROOT / ".jarvis-control" / "intake-queue.sqlite")
                    service.workflow.save(data["version"],data["digest"],data["handoff"],data["focus"])
                    return self.json(200,service.workflow_info())
                except (ValueError,TypeError,KeyError) as e:return self.json(400,{"error":str(e)})
                except (OSError,sqlite3.Error):return self.json(503,{"error":"Маршрут ролей недоступен"})

            if path_only == "/api/project-intake/register":
                if not origin or not isinstance(data,dict):return self.json(403,{"error":"Нужно локальное действие"})
                try:
                    root=ROOT / ".jarvis-control";run_id=data.get("id");op=intake_publish.queue(root,run_id,data.get("revision"),data.get("result_digest"))
                    v=project_intake_runner.IntakeService(root / "intake.sqlite",root / "intake-queue.sqlite").view(run_id);v["publication"]=op
                    return self.json(202,{"run":v})
                except (ValueError,TypeError,KeyError) as e:return self.json(400,{"error":str(e)})
                except (OSError,sqlite3.Error):return self.json(503,{"error":"Очередь регистрации недоступна"})
            if path_only in ("/api/project-intake/create","/api/project-intake/patch","/api/project-intake/start","/api/project-intake/accept","/api/project-intake/reopen","/api/project-intake/apply-workflow"):
                if not origin or not isinstance(data,dict):return self.json(403,{"error":"Нужно локальное действие"})
                try:
                    service=project_intake_runner.IntakeService(ROOT / ".jarvis-control" / "intake.sqlite", ROOT / ".jarvis-control" / "intake-queue.sqlite")
                    ident=data.get("id")
                    if path_only.endswith("/create"):result=service.create(ident,data.get("brief"))
                    elif path_only.endswith("/patch"):result=service.patch(ident,data.get("revision"),data.get("fields"),data.get("artifacts"))
                    elif path_only.endswith("/start"):
                        result=service.start(ident,data.get("revision"),data.get("author","codex"));service.kick()
                    elif path_only.endswith("/reopen"):result=service.reopen(ident,data.get("revision"))
                    elif path_only.endswith("/apply-workflow"):result=service.apply_workflow(ident,data.get("revision"),data.get("version"),data.get("digest"))
                    else:result=service.accept(ident,data.get("revision"),data.get("result_digest"))
                    return self.json(200,{"run":result})
                except (ValueError,KeyError,TypeError) as e:return self.json(400,{"error":str(e)})
                except (OSError,sqlite3.Error):return self.json(503,{"error":"Локальное создание проекта недоступно"})

            if path_only == "/api/gateway":
                if not origin or not isinstance(data,dict):return self.json(403,{"error":"Нужно локальное действие"})
                try:
                    g=gateway_live.Gateway(ROOT / ".jarvis-control");state=g.info();key=None
                    if data.get("command")=="issue":
                        allowed={r["model"] for r in state["routes"] if r["isolation_verified"]}
                        scopes=data.get("scopes");cap=data.get("per_minute");days=data.get("expires_days")
                        if not isinstance(scopes,list) or not scopes or any(not isinstance(x,str) or x not in allowed for x in scopes) or type(cap) is not int or not 1<=cap<=5 or type(days) is not int or not 1<=days<=30:raise ValueError("Выберите проверенный маршрут, лимит и срок")
                        key=g.keys.issue(data.get("name"),scopes,per_minute=cap,expires_seconds=days*86400)["key"]
                    elif data.get("command")=="revoke":g.keys.revoke(data.get("id"))
                    else:raise ValueError("Неизвестная команда")
                    state=g.info()
                    try:
                        import urllib.request
                        with urllib.request.urlopen("http://127.0.0.1:8766/health",timeout=1) as r:state["online"]=json.load(r).get("mode")=="local-subscription-agent-gateway"
                    except Exception:state["online"]=False
                    return self.json(200,{"state":state,**({"key":key} if key else {})})
                except (ValueError,TypeError,OSError,sqlite3.Error) as e:return self.json(400,{"error":str(e)})

            if path_only == "/api/watch":
                if not origin or not isinstance(data,dict):return self.json(403,{"error":"Нужно локальное действие"})
                try:
                    store=watch_runtime.WatchStore(ROOT / ".jarvis-control" / "watch.sqlite")
                    if data.get("command")=="enabled" and type(data.get("enabled")) is bool:store.set_meta("enabled","1" if data["enabled"] else "0")
                    elif data.get("command")=="feedback":store.feedback(data.get("id"),data.get("value"))
                    else:raise ValueError("Неизвестная команда Watch")
                    return self.json(200,store.status(include_history=True))
                except (OSError,ValueError,sqlite3.Error):return self.json(400,{"error":"Настройку Watch изменить не удалось"})

            if path_only == "/api/project-change":
                if not origin or not isinstance(data,dict):return self.json(403,{"error":"Нужно локальное действие"})
                try:return self.json(202,project_change.queue(ROOT / ".jarvis-control",data.get("project_id"),data.get("message_id"),data.get("kind"),data.get("target"),data.get("section","")))
                except (ValueError,KeyError,TypeError,OSError,sqlite3.Error) as e:return self.json(400,{"error":str(e) if isinstance(e,ValueError) else "Не удалось подготовить изменение"})

            if path_only == "/api/friday-offline":
                if not origin or not isinstance(data,dict):return self.json(403,{"error":"Нужно локальное действие"})
                try:
                    service=offline_project.Offline(ROOT / ".jarvis-control");pid=data.get("project_id");action=data.get("action")
                    if action=="send":
                        result=service.submit(pid,data.get("request_id"),data.get("message"));service.kick()
                        route_policy.Routes(ROOT / ".jarvis-control").record(data.get("request_id"),pid,"qwen","явный выбор Friday Offline")
                        return self.json(202,result)
                    if action=="save":return self.json(200,service.save(pid,data.get("message_id"),data.get("kind"),data.get("title"),data.get("body")))
                    if action in ("edit","review"):return self.json(200,service.revise(pid,data.get("id"),data.get("revision"),data.get("title"),data.get("body"),action))
                    raise ValueError("Неизвестное действие")
                except (ValueError,TypeError,KeyError) as e:return self.json(400,{"error":str(e)})
                except (OSError,sqlite3.Error):return self.json(503,{"error":"Локальные черновики недоступны"})

            if path_only == "/api/project-chat":
                if not origin or not isinstance(data,dict):return self.json(403,{"error":"Нужно локальное действие"})
                try:
                    ident=data.get("project_id");portfolio=json.loads((ROOT / ".jarvis-control" / "project-portfolio.json").read_text(encoding="utf-8"));p=next((p for p in portfolio.get("projects",[]) if p.get("id")==ident),None)
                    if not p:return self.json(400,{"error":"Проект не найден"})
                    message=data.get("message");rid=data.get("request_id")
                    if data.get("friday_draft") is None and isinstance(message,str):
                        direct=project_chat.ProjectChat(ROOT / ".jarvis-control" / "pm-decisions.sqlite",ROOT / ".jarvis-control" / "project-chat-queue.sqlite")
                        past=direct.view(ident)
                        action=project_actions.parse(message,[x["body"] for x in past])
                        if action:
                            if not isinstance(rid,str) or not project_chat.ID.fullmatch(rid):raise ValueError("Неверный ID запроса")
                            prior=next((x for x in past if x["id"]==rid),None)
                            if prior:
                                if prior["body"]!=message.strip():raise ValueError("Request ID conflict")
                                return self.json(200,{"id":rid,"route":"direct","open_tab":action["tab"]})
                            try:bundle=project_bundle.load(ident)
                            except (OSError,ValueError):bundle={}
                            result=project_actions.execute(ROOT / ".jarvis-control",ident,action,bundle)
                            direct.record_direct(ident,rid,message,{"name":p.get("name"),"local_action":action["kind"]},result["answer"])
                            route_policy.Routes(ROOT / ".jarvis-control").record(rid,ident,"direct","локальное действие в карточке")
                            return self.json(200,{"id":rid,"route":"direct","open_tab":result["open_tab"]})
                    if cloud_project_ops.parse(data.get("message")):
                        cloud=cloud_project_ops.CloudOps(ROOT / ".jarvis-control" / "cloud-project-ops.sqlite")
                        result=cloud.submit(ident,p.get("name"),data.get("request_id"),data.get("message"))
                        route_policy.Routes(ROOT / ".jarvis-control").record(data.get("request_id"),ident,"cloud","точная облачная команда")
                        return self.json(202,result)
                    d=portfolio_discussions.read().get("projects",{}).get(ident,{})
                    ctx={**{k:p.get(k) for k in ("name","owner","status","deadline","priority")},"registry_read_at":portfolio.get("readAt"),"next_step":d.get("task") or p.get("action"),"related":d.get("related") or p.get("related")}
                    try:ctx["brief"]=project_bundle.load(ident).get("brief","")[:2500]
                    except (OSError,ValueError):pass
                    message=data.get("message");rid=data.get("request_id");mode=data.get("mode","online")
                    handoff=data.get("friday_draft")
                    if handoff is not None:
                        if not isinstance(handoff,dict) or set(handoff)!={"id","revision"} or mode!="online" or message!="Подготовь проверенный документ по черновику Пятницы.":raise ValueError("Некорректная передача черновика.")
                        offline=offline_project.Offline(ROOT / ".jarvis-control")
                        h=offline.review_draft(ident,handoff["id"],handoff["revision"]);rid=h["request_id"];ctx["friday_handoff"]=h
                    elif mode=="auto":ctx["auto_history"]=offline_project.auto_history(ROOT / ".jarvis-control",ident)
                    if mode not in ("auto","online") or not isinstance(message,str):raise ValueError("Неверный режим")
                    route,reason,answer=route_policy.choose(message,ctx) if mode=="auto" else ("codex","Явный выбор JARVIS Online",None)
                    service=project_chat.ProjectChat(ROOT / ".jarvis-control" / "pm-decisions.sqlite",ROOT / ".jarvis-control" / "project-chat-queue.sqlite")
                    if route=="direct":result=service.record_direct(ident,rid,message,ctx,answer)
                    elif route=="qwen":
                        local=offline_project.Offline(ROOT / ".jarvis-control");result=local.submit(ident,rid,message);local.kick()
                    else:result=service.submit(ident,rid,message,ctx);service.kick()
                    route_policy.Routes(ROOT / ".jarvis-control").record(rid,ident,route,reason)
                    return self.json(202,result|{"route":route})
                except (ValueError,TypeError,KeyError) as e:return self.json(400,{"error":str(e)})
                except (OSError,sqlite3.Error):return self.json(503,{"error":"Локальное обсуждение недоступно"})
            if path_only in ("/api/storyboards/create","/api/storyboards/edit","/api/storyboards/append","/api/storyboards/approve","/api/storyboards/plan"):
                if not origin or not isinstance(data,dict):return self.json(403,{"error":"Нужно локальное действие"})
                try:
                    workspace_decisions.DecisionStore(ROOT / ".jarvis-control" / "pm-decisions.sqlite")
                    store=storyboard.Storyboards(ROOT / ".jarvis-control" / "pm-decisions.sqlite"); project_id=data.get("project_id")
                    if path_only.endswith("/create"):
                        portfolio=json.loads((ROOT / ".jarvis-control" / "project-portfolio.json").read_text(encoding="utf-8"))
                        if project_id not in {p.get("id") for p in portfolio.get("projects",[])}:return self.json(400,{"error":"Проект не найден"})
                        result=store.create(project_id,data.get("title"),data.get("slides"),audience=data.get("audience",""),language=data.get("language","ru"))
                    else:
                        ident=data.get("id");rev=data.get("expected_revision");draft=store.get(ident)
                        if draft["project_id"]!=project_id:return self.json(404,{"error":"Черновик не найден в проекте"})
                        if path_only.endswith("/edit"):result=store.edit_slide(ident,data.get("slide_id"),rev,data.get("patch"))
                        elif path_only.endswith("/append"):result=store.append_slide(ident,rev,data.get("slide"))
                        elif path_only.endswith("/approve"):result=store.approve(ident,rev)
                        else:return self.json(200,{"plan":store.generation_plan(ident,rev,data.get("selected"))})
                    return self.json(200,{"draft":result})
                except (ValueError,TypeError,KeyError) as e:return self.json(400,{"error":str(e)})
                except (OSError,sqlite3.Error):return self.json(503,{"error":"Локальное хранилище недоступно"})
            if path_only in ("/api/decisions/create","/api/decisions/resolve"):
                if not origin or not isinstance(data,dict):return self.json(403,{"error":"Нужно подтверждённое локальное действие"})
                store=workspace_decisions.DecisionStore(ROOT / ".jarvis-control" / "pm-decisions.sqlite")
                try:
                    if path_only.endswith("/create"):
                        project_id=data.get("project_id"); portfolio=json.loads((ROOT / ".jarvis-control" / "project-portfolio.json").read_text(encoding="utf-8"))
                        if project_id not in {p.get("id") for p in portfolio.get("projects",[])}:return self.json(400, {"error":"Проект не найден в текущем срезе"})
                        result=store.create(project_id,data.get("question"),data.get("source_url"),data.get("reason"),data.get("options"))
                    else:
                        result=store.resolve(data.get("id"),data.get("expected_revision"),data.get("status"),data.get("choice",""),data.get("note",""),data.get("followup",""))
                    return self.json(200, {"decision":result})
                except (ValueError,KeyError,TypeError) as e:return self.json(400,{"error":str(e)})
                except (OSError,sqlite3.Error):return self.json(503,{"error":"Локальные решения недоступны"})
            if self.path == "/api/projects/waiting":
                if not origin or not isinstance(data, dict):
                    return self.json(403, {"error": "Требуется локальный браузер"})
                try:
                    project = portfolio_discussions.apply(data.get("project"), data.get("patch"))
                    return self.json(200, project)
                except (ValueError, OSError) as exc:
                    return self.json(400, {"error": str(exc)})
            if self.path == "/api/projects/preferences":
                if not origin:
                    return self.json(403, {"error": "Требуется локальный браузер"})
                try:
                    return self.json(200, portfolio_preferences.save(data))
                except (ValueError, OSError) as exc:
                    return self.json(400, {"error": str(exc)})
            if self.path == "/api/projects/refresh":
                if not origin or not isinstance(data, dict):
                    return self.json(403, {"error": "Требуется локальный браузер"})
                try:
                    return self.json(200, project_portfolio.refresh())
                except Exception:
                    return self.json(503, {"error": "Прямое чтение реестра требует отдельного разрешения Google Sheets; текущий Drive OAuth сохраняет только файлы приложения. Используйте подтверждённый локальный срез или обновление карточки через Dot."})
            if self.path.startswith("/api/telegram/"):
                if not origin or not isinstance(data, dict):
                    return self.json(403, {"error": "Local browser required"})
                try:
                    folder = self.server.journal.collector
                    if self.path == "/api/telegram/preview":
                        return self.json(200, telegram_workspace.prepare(folder, 8))
                    if self.path == "/api/telegram/analyze":
                        return self.json(202, telegram_workspace.start(folder, data.get("token")))
                    if self.path == "/api/telegram/decision":
                        return self.json(200, telegram_workspace.decide(folder, data.get("id"), data.get("decision")))
                    if self.path == "/api/telegram/review-preview":
                        return self.json(200, telegram_workspace.prepare_review(folder))
                    if self.path == "/api/telegram/review":
                        return self.json(202, telegram_workspace.start_review(folder, data.get("token")))
                except (ValueError, TypeError, sqlite3.Error):
                    return self.json(400, {"error": "Операция недоступна или данные устарели"})
                return self.json(404, {"error": "Unknown operation"})
            if self.path == "/api/chrome":
                if not origin or not isinstance(data,dict) or set(data)!={"op"} or data["op"] not in ("start","test","stop"):
                    return self.json(403,{"ok":False})
                return self.json(200,chrome_cdp.request(data))
            if self.path == "/api/freefall":
                if not origin or not isinstance(data,dict): return self.json(403,{"ok":False})
                if data.get('op')=='open': return self.json(200,ff_control.action(data,self.server.journal))
                data.setdefault('device','air')
                return self.json(200,devices.dispatch(data,self.server.journal,ff_control))
            if self.path == "/api/audit":
                self.json(HTTPStatus.ACCEPTED, {"id": self.server.journal.start_audit()})
            elif self.path.startswith("/api/profiles/"):
                self.json(HTTPStatus.OK, self.server.journal.save_profile(self.path.rsplit("/", 1)[-1], data))
            elif self.path.startswith("/api/workflows/"):
                self.json(HTTPStatus.OK, self.server.journal.save_workflow(self.path.rsplit("/", 1)[-1], data))
            elif self.path.startswith("/api/handoff/"):
                run_id = self.path.rsplit("/", 1)[-1]
                if not re.fullmatch(r"[a-zA-Z0-9_-]{1,100}", run_id):
                    raise ValueError("Некорректный ID прогона")
                try:
                    result = self.server.journal.build_handoff_packet(run_id, write_latest=True)
                except OSError as exc:
                    return self.json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": str(exc), "latest_written": False})
                self.json(HTTPStatus.OK, result)
            elif self.path == "/api/ram/save":
                from ram_writer import save
                if not isinstance(data, dict) or set(data) - {"run_id", "summary", "project"}:
                    raise ValueError("RAM: допустимы run_id, summary, project")
                try:
                    result = save(data.get("run_id"), data.get("summary"), data.get("project"))
                except OSError as exc:
                    return self.json(HTTPStatus.SERVICE_UNAVAILABLE, {"ok": False, "error": str(exc)})
                self.json(HTTPStatus.OK, result)
            elif self.path == "/api/events":
                report = self.server.journal.emit(data)
                self.json(HTTPStatus.CREATED, {"ok": True, **({"review": report} if report else {})})
            elif self.path == "/api/pricing":
                self.json(HTTPStatus.OK, {"pricing": self.server.journal.save_pricing(data)})
            elif self.path == "/api/eval-rules":
                self.json(HTTPStatus.OK, {"eval_rules": self.server.journal.save_eval_rule(data)})
            elif self.path == "/api/retention":
                days = data.get("days", 30)
                keep = data.get("keep", 200)
                self.json(HTTPStatus.OK, self.server.journal.prune_runs(days=days, keep=keep))
            elif self.path == "/api/failures/resolve":
                fp = data.get("fingerprint")
                self.json(HTTPStatus.OK, self.server.journal.resolve_failure(fp))
            elif self.path == "/api/skills/sync":
                self.json(HTTPStatus.OK, {"skills": self.server.journal.skill_registry()})
            elif self.path == "/api/settings":
                self.json(HTTPStatus.OK, self.server.journal.save_settings(data))
            else:
                self.json(HTTPStatus.NOT_FOUND, {"error": "Операция не найдена"})
        except ValueError as exc:
            self.json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
        except sqlite3.Error:
            self.json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "Локальный журнал недоступен"})

    def log_message(self, *_args):
        pass


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--state", type=Path, default=ROOT / ".jarvis-control" / "state.sqlite")
    parser.add_argument("--collector", type=Path, default=HOME / ".jarvis-telegram")
    args = parser.parse_args()
    os.umask(0o077)
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        server.journal = Journal(args.state, args.collector)
        print(f"J.A.R.V.I.S. Control · http://127.0.0.1:{server.server_port}", flush=True)
        import ff_control, devices, chrome_cdp, remote_bridge
        server.bridge = remote_bridge.RemoteBridge(args.state, server.journal, ff_control, devices)
        devices.start(server.journal,ff_control)
        ff_control.threading.Thread(target=ff_control.watch,args=(server.journal,),daemon=True).start()
        if args.state.resolve()==(ROOT / ".jarvis-control" / "state.sqlite").resolve():
            harness_recovery.startup(ROOT / ".jarvis-control")
            offline_project.resume(ROOT / ".jarvis-control")
        server.serve_forever()
