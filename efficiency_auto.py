"""Local optimizer for durable Control tasks. Metadata-only, no model calls or writes.

Legacy Journal already runs efficiency.review after a run. This module covers the
new Harness queues without pretending an API price estimate is a subscription cost.
"""
from collections import Counter
from contextlib import ExitStack, closing, contextmanager
import math
import os
from pathlib import Path
import sqlite3
import stat
import time

import value_metrics

LIMIT = 400
DAY = 86400
TERMINAL = {"done", "succeeded", "blocked", "failed", "needs_check", "cancelled", "rejected", "uncertain"}
GATE = {"passed", "blocked", "unavailable", "needs_owner", "reviewing", "repairing", "local_source", "offline_unreviewed"}
ROUTES = {"direct", "qwen", "codex", "cloud", "gemini"}
PROVIDERS = {"codex", "gemini"}


@contextmanager
def readonly(root, filename):
    """Never create/change a database or follow a link to another user's data."""
    root = Path(root).absolute()
    path = root / filename
    try:
        p = path.lstat()
    except FileNotFoundError:
        yield None
        return
    folder = root.lstat()
    if not stat.S_ISDIR(folder.st_mode) or folder.st_uid != os.getuid() or folder.st_mode & 0o077:
        raise PermissionError("private metadata directory required")
    if root.is_symlink() or not stat.S_ISREG(p.st_mode) or p.st_uid != os.getuid() or p.st_mode & 0o077:
        raise PermissionError("private metadata database required")
    db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=0.2)
    try:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA query_only=ON")
        deadline = time.monotonic() + 0.25
        db.set_progress_handler(lambda: int(time.monotonic() > deadline), 1000)
        yield db
    finally:
        db.close()


def extract_gate(db, item):
    """Select only two allowlisted scalar JSON fields; never load raw output/audit issues."""
    if db is None:
        return None, None
    kind, ref = item.get("kind"), item.get("reference")
    if kind == "chat":
        row = db.execute("""
          SELECT CASE WHEN json_valid(quality) THEN json_extract(quality,'$.status') END,
                 CASE WHEN json_valid(quality) THEN json_extract(quality,'$.attempts') END
          FROM project_chat WHERE id=? LIMIT 1
        """, (ref,)).fetchone()
    elif kind == "export":
        row = db.execute("""
          SELECT CASE WHEN json_valid(quality) THEN json_extract(quality,'$.status') END,
                 CASE WHEN json_valid(quality) THEN json_extract(quality,'$.attempts') END
          FROM artifact_exports WHERE id=? LIMIT 1
        """, (ref,)).fetchone()
    elif kind == "intake" and item.get("step") == "review":
        # Match exact revision, not the newest review of another revision.
        row = db.execute("""
          SELECT CASE WHEN json_valid(r.result) THEN json_extract(r.result,'$.quality.status') END,
                 CASE WHEN json_valid(r.result) THEN json_extract(r.result,'$.quality.attempts') END
          FROM tasks t JOIN intake_results r
           ON r.run_id=CASE WHEN json_valid(t.payload) THEN json_extract(t.payload,'$.run') END
          AND r.revision=CASE WHEN json_valid(t.payload) THEN json_extract(t.payload,'$.revision') END
          WHERE t.id=? AND r.step_id='review' LIMIT 1
        """, (item.get("id"),)).fetchone()
    else:
        return None, None
    if not row:
        return None, None
    return (row[0] if isinstance(row[0], str) and row[0] in GATE else None,
            row[1] if type(row[1]) is int and row[1] in (1, 2) else None)


def task_advice(item, gate=None, gate_attempts=None):
    """Terminal status is not owner acceptance. Quality has its own verdict."""
    status = item.get("status")
    if status not in TERMINAL:
        return None
    if gate not in GATE:
        gate = None
    n = item.get("attempts")
    queue_attempts = n if type(n) is int and 0 <= n <= 100 else None
    if item.get("kind") == "offline" and status in {"done", "succeeded"}:
        gate = "offline_unreviewed"
    if status in {"needs_check", "uncertain"}:
        quality, action = "Результат не подтверждён", "Сначала перечитать целевой объект/результат; не повторять неясное действие."
    elif gate in {"blocked", "unavailable", "needs_owner", "reviewing", "repairing"}:
        quality = "Независимый контроль не пройден"
        action = {"unavailable": "Проверить доступность/резерв проверяющего; не переходить на платный API.",
                  "needs_owner": "Уточнить отсутствующие факты и критерии у владельца.",
                  "blocked": "Уточнить источники и критерии приёмки; отдельное согласование новой редакции.",
                  "reviewing": "Проверить журнал завершения контроля; не считать черновик принятым.",
                  "repairing": "Проверить журнал исправления; не считать черновик принятым."}[gate]
    elif status in {"blocked", "failed"}:
        quality, action = "Задача остановлена", "Найти причину и проверить контрольную точку; повтор только после подтверждения."
    elif status in {"cancelled", "rejected"}:
        quality, action = "Выполнение прекращено", "Не возобновлять без нового решения владельца."
    elif gate == "passed":
        quality = "Независимый контроль пройден; приёмка отдельно"
        action = ("Для следующей редакции сразу передавать критерии приёмки и проверенные источники, сохраняя независимый контроль."
                  if gate_attempts == 2 else "Сохранить текущую схему проверки как базу; сравнить качество и измеренные токены на сходной задаче.")
    elif gate == "local_source":
        quality, action = "Локальное поле источника", "Для точных полей реестра сохранять прямой маршрут без генерации; проверять дату источника."
    elif gate == "offline_unreviewed":
        quality, action = "Локальный результат без независимой проверки", "Короткие вопросы оставлять локальными; важный черновик отправлять на проверку по явному решению."
    else:
        quality, action = "Исполнение завершено; отдельная проверка не зарегистрирована", "Сверить конечный результат и зафиксировать факт приёмки; не считать отсутствие замечаний успехом контроля."
    extra = None
    if queue_attempts is not None and queue_attempts > 1:
        extra = "Повторные попытки зафиксированы: проверить, какие чтения совпадают; не повторять внешние действия вслепую."
    return {"quality": quality, "action": action, "gate_status": gate or "unknown",
            "gate_attempts": gate_attempts if type(gate_attempts) is int and gate_attempts in (1, 2) else None,
            "queue_attempts": queue_attempts, "extra": extra}


def query_rows(db, sql, params):
    if db is None:
        return [], False
    rows = db.execute(sql, params).fetchall()
    return rows[:LIMIT], len(rows) > LIMIT


def model_metadata(root, cutoff):
    with readonly(root, "model-execution.sqlite") as db:
        rows, cut = query_rows(db, """
            SELECT provider,state,
             CASE WHEN json_valid(usage) THEN json_extract(usage,'$.total_tokens') END AS total,
             CASE WHEN json_valid(usage) THEN json_extract(usage,'$.input_tokens') END AS inp,
             CASE WHEN json_valid(usage) THEN json_extract(usage,'$.output_tokens') END AS out
            FROM jobs WHERE started>=? ORDER BY started DESC LIMIT ?
        """, (cutoff, LIMIT + 1))
    providers = {}
    for r in rows:
        if r["provider"] not in PROVIDERS:
            continue
        x = providers.setdefault(r["provider"], {"calls": 0, "completed": 0, "stopped": 0,
                                                 "uncertain": 0, "running": 0, "reported_tokens": 0,
                                                 "token_samples": 0})
        x["calls"] += 1
        state = r["state"]
        x[{"done": "completed", "blocked": "stopped", "running": "running"}.get(state, "uncertain")] += 1
        # Same literal provider-report semantics as model_execution.metrics; no gateway double count.
        v = r["total"]
        if type(v) is not int and type(r["inp"]) is int and type(r["out"]) is int and r["inp"] >= 0 and r["out"] >= 0:
            v = r["inp"] + r["out"]
        if type(v) is int and 0 <= v < 10**12:
            x["reported_tokens"] += v
            x["token_samples"] += 1
    return providers, cut


def route_metadata(root, cutoff):
    with readonly(root, "route-events.sqlite") as db:
        rows, cut = query_rows(db, "SELECT route FROM events WHERE created>=? ORDER BY created DESC LIMIT ?", (cutoff, LIMIT + 1))
    return dict(Counter(r["route"] for r in rows if r["route"] in ROUTES)), cut


def value_baseline(root):
    """Reuse manual, observed outcomes; do not infer owner time from queue latency."""
    with readonly(root, "value.sqlite3") as db:
        rows, cut = query_rows(db, """SELECT task,method,elapsed_min,owner_min,cost_usd,accepted,rework_min
            FROM outcomes ORDER BY recorded DESC LIMIT ?""", (LIMIT + 1,))
    valid = []
    for r in rows:
        if r["task"] not in value_metrics.TASKS or r["method"] not in {"manual", "single", "jarvis"} or r["accepted"] not in (0, 1):
            continue
        nums = [r["elapsed_min"], r["owner_min"], r["rework_min"]] + ([] if r["cost_usd"] is None else [r["cost_usd"]])
        if all(type(n) in (int, float) and math.isfinite(n) and 0 <= n < 10**12 for n in nums):
            valid.append(r)
    class BoundedRows:
        def execute(self, _):
            return iter(valid)
    report = value_metrics.report(BoundedRows())
    comparisons = []
    for task, groups in report["comparisons"].items():
        for baseline, v in groups.items():
            sizes = v["sample_sizes"]
            # Conservative display threshold, same acceptance; even then descriptive, not causal.
            if min(sizes) >= 3 and sizes == v["accepted"]:
                comparisons.append({"task": task, "baseline": baseline, "sample_sizes": sizes,
                    "owner_median_difference_min": v["owner_minutes_saved"],
                    "elapsed_median_difference_min": v["elapsed_minutes_saved"]})
    return {"observations": len(valid), "comparable_medians": comparisons, "bounded": cut}


def advise(root, items, now=None):
    """Annotate the current bounded Harness display and calculate aggregate metadata."""
    now = time.time() if now is None else now
    warnings = []
    db_names = {"chat": "pm-decisions.sqlite", "export": "artifact-exports.sqlite", "intake": "intake.sqlite"}
    with ExitStack() as stack:
        dbs = {}
        for kind, filename in db_names.items():
            try:
                dbs[kind] = stack.enter_context(readonly(root, filename))
            except (OSError, sqlite3.Error, ValueError):
                warnings.append("quality_" + kind)
                dbs[kind] = None
        for item in items:
            if item.get("status") not in TERMINAL:
                continue
            try:
                gate, cnt = extract_gate(dbs.get(item.get("kind")), item)
            except (sqlite3.Error, OSError, ValueError, TypeError):
                warnings.append("quality_" + str(item.get("kind")) if item.get("kind") in db_names else "quality")
                gate, cnt = None, None
            item["efficiency"] = task_advice(item, gate, cnt)
    recent = [r for r in items if r.get("efficiency") and type(r.get("updated")) in (int, float) and r["updated"] >= now - DAY]
    gates = Counter(r["efficiency"]["gate_status"] for r in recent)
    statuses = Counter(r["status"] for r in recent)
    models, routes, base = {}, {}, {"observations": 0, "comparable_medians": [], "bounded": False}
    model_cut = route_cut = False
    for name, reader in (("models", lambda: model_metadata(root, now-DAY)),
                         ("routes", lambda: route_metadata(root, now-DAY)),
                         ("value", lambda: value_baseline(root))):
        try:
            value = reader()
            if name == "models": models, model_cut = value
            elif name == "routes": routes, route_cut = value
            else: base = value
        except (OSError, sqlite3.Error, ValueError, TypeError):
            warnings.append(name)
    recommendations = []
    def rec(priority, axis, evidence, action, check):
        recommendations.append({"priority": priority, "axis": axis, "evidence": evidence,
                                "action": action, "check": check})
    if gates["unavailable"]:
        rec("P1", "Качество", f"Проверяющий недоступен: {gates['unavailable']} записей",
            "Проверять подписочную квоту до запуска и сохранять ограничения; не заменять независимую проверку платным вызовом.",
            "Количество остановок после проверки доступности.")
    if gates["blocked"] or gates["needs_owner"]:
        rec("P1", "Качество", f"Контроль остановил/уточняет: {gates['blocked'] + gates['needs_owner']}",
            "До генерации уточнять источники, граничные условия и критерии приёмки; не утверждать непроверенное.",
            "Доля подтверждённых независимых проверок на сопоставимых задачах.")
    ambiguous = statuses["needs_check"] + statuses["uncertain"]
    if ambiguous:
        rec("P1", "Архитектура", f"Неясных результатов в выборке: {ambiguous}",
            "Сначала проверять фактические записи/результаты; не повторять неясные операции.",
            "Количество неопределённых результатов и дублирующих действий.")
    stopped = statuses["blocked"] + statuses["failed"]
    if stopped:
        rec("P1", "Эффективность", f"Остановленных задач в выборке: {stopped}",
            "Проверять зависимость, доступность локальной модели и резерв облачной модели перед запуском; повтор только с контрольной точкой.",
            "Количество остановок и повторных попыток.")
    repaired = sum(r["efficiency"]["gate_attempts"] == 2 for r in recent)
    if repaired:
        rec("P2", "Качество", f"Второй проход контроля: {repaired}",
            "В первоначальную задачу добавить конкретный критерий проверки и подтверждённые источники; не отключать контроль.",
            "Доля задач, проходящих независимый контроль с первого раза.")
    retried = sum((r["efficiency"]["queue_attempts"] or 0) > 1 for r in recent)
    if retried:
        rec("P2", "Стоимость", f"Несколько запусков: {retried} записей",
            "Сравнить повторные чтения, переиспользовать только актуальные совпадающие данные; отдельные действия не объединять.",
            "Фактические попытки и токены на одинаковой задаче.")
    reported = sum(x["token_samples"] for x in models.values())
    completed = sum(x["completed"] for x in models.values())
    calls = sum(x["calls"] for x in models.values())
    if calls and reported < calls:
        rec("P2", "Стоимость", f"Отчёты токенов: {reported}/{calls} зарегистрированных вызовов",
            "Использовать только фактические счётчики CLI; пропущенные не заменять оценкой или предполагаемой стоимостью подписки.",
            "Доля вызовов с отчётом токенов.")
    if routes:
        rec("P2", "Маршрутизация", f"Прямые поля: {routes.get('direct',0)}, Qwen: {routes.get('qwen',0)}, Codex: {routes.get('codex',0)}",
            "Точные поля читать напрямую, короткие сводки обсуждать локально через AUTO. Значимые документы оставлять сильному автору и независимому проверяющему.",
            "Фактическая доля прямых/локальных маршрутов при сохранённой приёмке.")
    if not base["comparable_medians"]:
        rec("P2", "Измерение", f"Наблюдений ручного измерения: {base['observations']}; сопоставимой базы пока нет",
            "Замерить одинаковые задачи вручную и в JARVIS: время владельца, итоговую приёмку и доработку; минимум 3 успешных примера на метод.",
            "Медиана времени владельца/исполнения и число принятых результатов; без обещания экономии.")
    return {"mode": "Локальный детерминированный анализ (без вызова моделей)", "window_hours": 24,
            "shown_terminal_tasks": len(recent), "task_scope": "Последние видимые записи Harness за 24ч, не все запуски",
            "gate_counts": dict(gates), "models": models, "routes": routes, "values": base,
            "model_sample_truncated": model_cut, "route_sample_truncated": route_cut,
            "source_limit": LIMIT, "reported_tokens_only": True, "subscription_cost_per_call": None,
            "warnings": sorted(set(warnings)), "recommendations": recommendations[:8]}
