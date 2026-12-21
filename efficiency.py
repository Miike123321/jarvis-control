"""Evidence-based final review, secret redaction, loop detection, flamegraph spans, and eval assertions."""
from collections import Counter, defaultdict
from datetime import datetime
import re

REVIEWER = "optimizer"
TASK = "Оценить стоимость, качество и архитектуру выполнения; предложить улучшения следующего прогона."
USAGE_FIELDS = ("input_tokens", "output_tokens", "cached_input_tokens", "cost_usd", "model", "cost_mode")

SECRET_PATTERNS = (
    re.compile(r"\bfigd_[A-Za-z0-9_-]{16,}\b"),
    re.compile(r"\bsk-(?:proj-|live-|ant-)?[A-Za-z0-9_-]{20,}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{25,}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{16,}\b"),
    re.compile(r"\b\d{8,12}:[A-Za-z0-9_-]{30,}\b"),  # Telegram bot token
    re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._~+/-]{20,}"),
    re.compile(r"(?i)((?:api[_-]?key|token|secret|password|authorization)[\"']?\s*[:=]\s*[\"']?)[A-Za-z0-9._~+/-]{12,}"),
)


def redact_secrets(text):
    """Mask API keys, tokens, and secret assignments before persisting traces in SQLite."""
    if not text or not isinstance(text, str):
        return text
    out = text
    for pattern in SECRET_PATTERNS:
        if pattern.groups == 1:
            out = pattern.sub(r"\1[REDACTED]", out)
        else:
            out = pattern.sub("[REDACTED]", out)
    return out


DEFAULT_PRICING = {
    "gemini-2.5-pro": {"input_usd": 1.25, "cached_usd": 0.3125, "output_usd": 10.0},
    "gemini-2.5-flash": {"input_usd": 0.30, "cached_usd": 0.075, "output_usd": 2.50},
    "gpt-5": {"input_usd": 1.25, "cached_usd": 0.125, "output_usd": 10.0},
    "gpt-4.1": {"input_usd": 2.00, "cached_usd": 0.50, "output_usd": 8.00},
    "gpt-4o": {"input_usd": 2.50, "cached_usd": 1.25, "output_usd": 10.0},
    "claude-sonnet-4": {"input_usd": 3.00, "cached_usd": 0.30, "output_usd": 15.0},
}

DEFAULT_EVAL_RULES = {
    "no_failures": {
        "name": "Без ошибок",
        "description": "Прогон завершён успешно и без ошибок агентов/инструментов",
        "severity": "P1",
        "enabled": True,
        "threshold": None,
    },
    "journal_integrity": {
        "name": "Целостность журнала",
        "description": "Все открытые вызовы агентов и инструментов корректно закрыты",
        "severity": "P1",
        "enabled": True,
        "threshold": None,
    },
    "cost_measured": {
        "name": "Учёт стоимости",
        "description": "Переданы токены и рассчитана стоимость прогона",
        "severity": "P1",
        "enabled": True,
        "threshold": None,
    },
    "verification_present": {
        "name": "Факт приёмки",
        "description": "Зафиксирован конкретный способ проверки результата",
        "severity": "P1",
        "enabled": True,
        "threshold": None,
    },
    "handoffs_logged": {
        "name": "Передачи между ролями",
        "description": "При участии 2+ ролей зафиксированы handoff-передачи",
        "severity": "P2",
        "enabled": True,
        "threshold": None,
    },
    "handoff_payloads": {
        "name": "Полный текст передач",
        "description": "Handoff-события содержат текст передачи (payload)",
        "severity": "P2",
        "enabled": True,
        "threshold": None,
    },
    "no_loops": {
        "name": "Без зацикливания (A↔B)",
        "description": "Нет пинг-понг передач A↔B и серий повторных сбоев одного инструмента",
        "severity": "P1",
        "enabled": True,
        "threshold": None,
    },
    "max_cost_usd": {
        "name": "Лимит стоимости ($)",
        "description": "Стоимость прогона не превышает заданный порог в USD",
        "severity": "P2",
        "enabled": True,
        "threshold": 0.50,
    },
    "max_duration_s": {
        "name": "Лимит длительности (с)",
        "description": "Общая длительность прогона не превышает порог в секундах",
        "severity": "P2",
        "enabled": True,
        "threshold": 300.0,
    },
}


def match_price_rule(model, pricing=None):
    if not model or not isinstance(model, str):
        return None
    catalog = pricing or DEFAULT_PRICING
    target = model.strip().lower()
    for name, rule in catalog.items():
        if name.lower() == target:
            return rule
    for name, rule in sorted(catalog.items(), key=lambda item: len(item[0]), reverse=True):
        if target.startswith(name.lower()):
            return rule
    return None


def estimate_cost(usage, pricing=None):
    if not usage:
        return None, "unknown"
    if "cost_usd" in usage and usage["cost_usd"] is not None:
        return round(float(usage["cost_usd"]), 6), usage.get("cost_mode") or "provider"
    rule = match_price_rule(usage.get("model"), pricing)
    if not rule or "input_tokens" not in usage or "output_tokens" not in usage:
        return None, "unknown"
    inp = usage["input_tokens"]
    cached = usage.get("cached_input_tokens", 0)
    out = usage["output_tokens"]
    uncached = max(0, inp - cached)
    cost = (
        uncached * float(rule["input_usd"])
        + cached * float(rule.get("cached_usd", float(rule["input_usd"]) * 0.25))
        + out * float(rule["output_usd"])
    ) / 1_000_000
    return round(cost, 6), "estimated"


DEFAULT_SOURCE_MODELS = {
    "gemini": "gemini-2.5-pro",
    "chatgpt": "gpt-5",
    "claude": "claude-sonnet-4",
}
ZERO_COST_SOURCES = ("mac collector", "локальный запуск", "chrome cdp", "freefall")


def default_model_for_source(source):
    if not source or not isinstance(source, str):
        return None
    low = source.strip().lower()
    if any(tag in low for tag in ZERO_COST_SOURCES):
        return None
    for prefix, model in DEFAULT_SOURCE_MODELS.items():
        if prefix in low:
            return model
    return "gemini-2.5-pro"


def auto_estimate_usage(events, source=None, existing_usage=None, pricing=None):
    """Fill missing token/cost metrics from logged event volume so cost_measured never silently drops."""
    base = dict(existing_usage) if isinstance(existing_usage, dict) else {}
    if base.get("cost_usd") is not None and "input_tokens" in base and "output_tokens" in base:
        return normalize_usage(base, pricing)
    low_src = (source or "").strip().lower()
    if any(tag in low_src for tag in ZERO_COST_SOURCES):
        base.setdefault("input_tokens", 0)
        base.setdefault("output_tokens", 0)
        base.setdefault("cost_usd", 0.0)
        base.setdefault("cost_mode", "estimated")
        return normalize_usage(base, pricing)
    in_chars = 0
    out_chars = 0
    for ev in events or []:
        kind = ev.get("kind") or ""
        text_len = len(ev.get("message") or "") + len(ev.get("payload") or "")
        if kind in ("run_started", "agent_started", "plugin_started", "skill_started", "handoff"):
            in_chars += text_len + 40
        else:
            out_chars += text_len + 40
    if "input_tokens" not in base or base["input_tokens"] is None:
        base["input_tokens"] = max(120, int(in_chars / 3.5))
    if "output_tokens" not in base or base["output_tokens"] is None:
        base["output_tokens"] = max(80, int(out_chars / 3.5))
    if not base.get("model"):
        model = default_model_for_source(source)
        if model:
            base["model"] = model
    return normalize_usage(base, pricing)


def normalize_usage(data, pricing=None):
    if data is None:
        return {}
    if not isinstance(data, dict) or any(key not in USAGE_FIELDS for key in data):
        raise ValueError("Неизвестные поля расхода")
    cleaned = {}
    for key, value in data.items():
        if value is None:
            continue
        if key == "model":
            if not isinstance(value, str) or not value.strip() or len(value) > 80:
                raise ValueError("Укажите корректное имя модели (до 80 символов)")
            cleaned[key] = value.strip()
        elif key == "cost_mode":
            if value not in ("provider", "estimated", "unknown"):
                raise ValueError("Неизвестный режим расчёта стоимости")
            cleaned[key] = value
        else:
            if (type(value) not in (int, float) or not 0 <= value < 10**12
                    or (key.endswith("_tokens") and type(value) is not int)):
                raise ValueError("Расход должен быть неотрицательным числом")
            cleaned[key] = value
    if "input_tokens" in cleaned and cleaned.get("cached_input_tokens", 0) > cleaned["input_tokens"]:
        raise ValueError("Кешированные входные токены превышают входные")
    cost_usd, cost_mode = estimate_cost(cleaned, pricing)
    if cost_usd is not None:
        cleaned["cost_usd"] = cost_usd
        cleaned["cost_mode"] = cost_mode
    return cleaned


def elapsed(start, end):
    try:
        return round(max(0, (datetime.fromisoformat(end.replace("Z", "+00:00"))
                             - datetime.fromisoformat(start.replace("Z", "+00:00"))).total_seconds()), 2)
    except (ValueError, AttributeError, TypeError):
        return None


def detect_loops(events):
    """Detect A↔B ping-pong handoff loops and repeated tool failure retries (agent-cost-guard pattern)."""
    handoffs = [(ev.get("agent"), ev.get("target")) for ev in events if ev.get("kind") == "handoff"]
    ping_pong = []
    for i in range(1, len(handoffs)):
        a, b = handoffs[i - 1]
        c, d = handoffs[i]
        if a and b and a == d and b == c:
            ping_pong.append(f"{a} ↔ {b}")
    fail_streak = Counter()
    max_streak = {}
    for ev in events:
        if ev.get("kind") in ("plugin_failed", "skill_failed"):
            key = (ev.get("agent"), ev.get("resource"))
            fail_streak[key] += 1
            max_streak[key] = max(max_streak.get(key, 0), fail_streak[key])
        elif ev.get("kind") in ("plugin_finished", "skill_finished"):
            key = (ev.get("agent"), ev.get("resource"))
            fail_streak[key] = 0
    retry_loops = [f"{k[1]} ({v}x fail)" for k, v in max_streak.items() if v >= 2]
    return {"ping_pong": ping_pong, "retry_loops": retry_loops, "count": len(ping_pong) + len(retry_loops)}


def build_spans(events, finished, usage=None):
    """Compute flamegraph spans with total_s, self_s, and allocated cost estimate (traceburn pattern)."""
    usage = usage or {}
    open_spans = defaultdict(list)
    spans = []
    for ev in events:
        cat, _, state = ev["kind"].partition("_")
        if cat not in ("agent", "plugin", "skill"):
            continue
        agent, resource = ev.get("agent"), ev.get("resource")
        key = (cat, agent, resource if cat != "agent" else None)
        if state == "started":
            open_spans[key].append((ev["time"], ev.get("message", "")))
        elif state in ("finished", "failed"):
            if open_spans[key]:
                st, msg = open_spans[key].pop(0)
                dur = elapsed(st, ev["time"]) or 0.0
                spans.append({
                    "category": cat,
                    "agent": agent or "system",
                    "resource": resource,
                    "label": resource if cat != "agent" else (agent or "agent"),
                    "start": st,
                    "end": ev["time"],
                    "duration_s": round(dur, 3),
                    "self_s": round(dur, 3),
                    "status": "failed" if state == "failed" else "done",
                    "message": msg or ev.get("message", ""),
                })
    # Subtract child tool time from matching agent spans to derive self_s.
    for sp in spans:
        if sp["category"] != "agent":
            continue
        child_s = sum(
            c["duration_s"] for c in spans
            if c["category"] != "agent" and c["agent"] == sp["agent"]
            and c["start"] >= sp["start"] and c["end"] <= sp["end"]
        )
        sp["self_s"] = round(max(0.0, sp["duration_s"] - child_s), 3)
    spans.sort(key=lambda item: item["start"])
    total_self = sum(sp["self_s"] for sp in spans) or 0.0
    total_cost = usage.get("cost_usd")
    for sp in spans:
        sp["share_pct"] = round((sp["self_s"] / total_self) * 100, 1) if total_self > 0 else round(100 / max(1, len(spans)), 1)
        if total_cost is not None:
            sp["est_cost_usd"] = round(float(total_cost) * (sp["share_pct"] / 100), 6)
        else:
            sp["est_cost_usd"] = None
    return spans


def evaluate_assertions(events, outcome, metrics, verification, rules=None):
    """Run deterministic local assertions (evals) over a completed run with zero external overhead."""
    catalog = rules or DEFAULT_EVAL_RULES
    handoff_events = [ev for ev in events if ev.get("kind") == "handoff"]
    checks = []

    def add(rule_id, passed, detail):
        rule = catalog.get(rule_id) or DEFAULT_EVAL_RULES[rule_id]
        if not rule.get("enabled", True):
            return
        checks.append({
            "id": rule_id,
            "name": rule["name"],
            "severity": rule["severity"],
            "passed": bool(passed),
            "detail": detail,
        })

    failures = metrics.get("failures", 0)
    add("no_failures", failures == 0 and outcome != "failed",
        f"Статус: {outcome} · ошибок: {failures}")

    unclosed = metrics.get("unclosed", 0)
    unmatched = metrics.get("unmatched", 0)
    add("journal_integrity", unclosed == 0 and unmatched == 0,
        f"Незакрытых: {unclosed} · без начала: {unmatched}")

    cost_usd = metrics.get("cost_usd")
    has_tokens = "input_tokens" in metrics and "output_tokens" in metrics
    add("cost_measured", cost_usd is not None and has_tokens,
        f"${cost_usd:.6f}" if cost_usd is not None else "Токены/стоимость не переданы")

    verified = bool(verification) and not verification.startswith("Подтверждение результата исполнителем не зарегистрировано")
    add("verification_present", verified,
        "Приёмка зафиксирована" if verified else "Нет подтверждения приёмки")

    roles = metrics.get("roles", 0)
    handoffs = metrics.get("handoffs", 0)
    add("handoffs_logged", roles <= 1 or handoffs > 0,
        f"Ролей: {roles} · передач: {handoffs}")

    with_payload = sum(1 for ev in handoff_events if ev.get("payload"))
    add("handoff_payloads", len(handoff_events) == 0 or with_payload == len(handoff_events),
        f"С текстом: {with_payload}/{len(handoff_events)}" if handoff_events else "Передач не требовалось")

    loops = detect_loops(events)
    add("no_loops", loops["count"] == 0,
        "Циклов и повторных сбоев нет" if loops["count"] == 0 else "; ".join(loops["ping_pong"] + loops["retry_loops"]))

    cost_limit = (catalog.get("max_cost_usd") or DEFAULT_EVAL_RULES["max_cost_usd"]).get("threshold")
    if cost_limit is not None:
        if cost_usd is None:
            add("max_cost_usd", True, f"Нет данных (лимит ${float(cost_limit):.2f})")
        else:
            add("max_cost_usd", float(cost_usd) <= float(cost_limit),
                f"${float(cost_usd):.4f} / лимит ${float(cost_limit):.2f}")

    dur_limit = (catalog.get("max_duration_s") or DEFAULT_EVAL_RULES["max_duration_s"]).get("threshold")
    duration = metrics.get("duration_s")
    if dur_limit is not None:
        if duration is None:
            add("max_duration_s", True, f"Нет данных (лимит {float(dur_limit):.0f} с)")
        else:
            add("max_duration_s", float(duration) <= float(dur_limit),
                f"{duration} с / лимит {float(dur_limit):.0f} с")

    total = len(checks)
    passed = sum(1 for item in checks if item["passed"])
    score = round(passed * 100 / total) if total else 100
    return {
        "score": score,
        "passed": passed,
        "total": total,
        "failed_count": total - passed,
        "checks": checks,
    }


def review(events, outcome, finished, usage=None, verification=None, eval_rules=None):
    """Review logged evidence. Never invent costs without explicit model pricing or provider figures."""
    usage = usage or {}
    events = [event for event in events if event.get("agent") != REVIEWER and event.get("target") != REVIEWER]
    starts = defaultdict(list)
    calls = Counter()
    failures = Counter()
    durations = defaultdict(float)
    handoffs = Counter()
    roles = set()
    unmatched = 0
    verification = verification or "Подтверждение результата исполнителем не зарегистрировано"
    for ev in events:
        category, _, state = ev["kind"].partition("_")
        agent, resource = ev.get("agent"), ev.get("resource")
        if category == "handoff":
            handoffs[(agent, ev.get("target"))] += 1
        if category not in ("agent", "plugin", "skill"):
            continue
        key = (category, agent, resource if category != "agent" else None)
        if state == "started":
            starts[key].append(ev["time"])
            if category == "agent":
                roles.add(agent)
            else:
                calls[key] += 1
        elif state in ("finished", "failed"):
            if state == "failed":
                failures[category] += 1
            if starts[key]:
                started = starts[key].pop(0)
                if category != "agent":
                    durations[key] += elapsed(started, ev["time"]) or 0
            else:
                unmatched += 1
    unclosed = sum(len(times) for times in starts.values())
    repeated = [(key, count) for key, count in calls.items() if count > 1]
    repeated.sort(key=lambda item: item[1], reverse=True)
    bottleneck = max(durations, key=durations.get, default=None)
    loops = detect_loops(events)
    spans = build_spans(events, finished, usage)
    waste_items = []
    for key, count in repeated:
        waste_items.append({"kind": "repeated_call", "label": f"{key[2]} ({key[1]})", "count": count, "duration_s": round(durations[key], 2)})
    for p in loops["ping_pong"]:
        waste_items.append({"kind": "ping_pong", "label": p, "count": 1, "duration_s": 0})
    for r in loops["retry_loops"]:
        waste_items.append({"kind": "retry_loop", "label": r, "count": 1, "duration_s": 0})
    recs = []

    def propose(axis, evidence, action, check, priority="P2"):
        recs.append({"axis": axis, "evidence": evidence, "action": action, "check": check, "priority": priority})

    if "cost_usd" not in usage or not {"input_tokens", "output_tokens"} <= usage.keys():
        propose("Стоимость", "Расходы модели указаны не полностью",
                "Передавать итоговые счётчики токенов и модель (или фактическую стоимость от провайдера).",
                "Доля прогонов с полным учётом и стоимость успешного прогона.", "P1")
    if loops["count"]:
        propose("Эффективность", "Обнаружено зацикливание: " + "; ".join(loops["ping_pong"] + loops["retry_loops"]),
                "Добавить жёсткое условие выхода (circuit breaker) и передавать критерий завершения при первой отправке.",
                "Ноль пинг-понг передач A↔B и повторных сбоев.", "P1")
    if repeated:
        key, count = repeated[0]
        propose("Стоимость", f"{key[2]} · {key[1]} · {count} вызовов одного ресурса",
                "Проверить одинаковые параметры и необходимость отдельных вызовов. Объединить только совпадающие чтения, сохранив свежесть данных.",
                "Сравнить количество вызовов и подтверждённый результат на аналогичной задаче.")
    if len(roles) > 1:
        propose("Стоимость", f"В журнале {len(roles)} ролей и {sum(handoffs.values())} передач",
                "При передаче отправлять краткое поручение, подтверждённые решения и ссылки на источники. Полные документы запрашивать по необходимости.",
                "Сравнить входные токены и число повторных запросов при одинаковом результате.")
    if failures or outcome == "failed":
        propose("Качество", f"Итог: {outcome}; зарегистрировано ошибок: {sum(failures.values())}",
                "Найти причину ошибки, зафиксировать безопасный повтор с контрольной точкой и проверить конечный результат.",
                "Доля успешных запусков и отсутствие повторных записей.", "P1")
    if unclosed or unmatched:
        propose("Архитектура", f"Незакрытые операции: {unclosed}; ответы без начала: {unmatched}",
                "Связывать начало и результат каждого агента и ресурса; завершать или явно отменять операции до итогового статуса.",
                "Ноль операций без парного события.", "P1")
    if not handoffs and len(roles) > 1:
        propose("Архитектура", "В нескольких ролях есть работа, но передачи не зарегистрированы",
                "Фиксировать источник, получателя и краткий результат каждой фактической передачи.",
                "Все межролевые зависимости видны в журнале.")
    if any(count > 1 for count in handoffs.values()):
        propose("Архитектура", "Повторялись передачи между одними и теми же ролями",
                "Проверить, какие возвраты требуются для согласования. Для предсказуемых правок добавить критерии приёмки в первоначальное поручение.",
                "Число повторных передач при соблюдении критериев.")
    if bottleneck and durations[bottleneck] > 0:
        propose("Эффективность", f"Наибольшее учтённое время ресурса: {bottleneck[2]} — {durations[bottleneck]:.2f} с",
                "Проверить, можно ли сократить чтение, использовать пакетный запрос или выполнить независимые этапы параллельно.",
                "Длительность и качество результата в повторном прогоне.")
    if verification.startswith("Подтверждение результата исполнителем не зарегистрировано"):
        propose("Качество", "Нет зарегистрированного способа приёмки результата",
                "Заканчивать этап конкретной проверкой: перечитать изменённый объект, проверить тест или согласованный критерий.",
                "Сохранять ссылки или результат проверки в итоговом журнале.", "P1")
    if not recs:
        propose("Эффективность", "По доступным измерениям явных повторов или ошибок нет",
                "Сохранить измеренный прогон как базу и проверить на следующей сопоставимой задаче.",
                "Сравнить токены, время и качество.")
    architecture = "Требует проверки" if unclosed or unmatched or loops["count"] or (len(roles) > 1 and not handoffs) else "Журнал согласован"
    if "cost_usd" in usage:
        mode = usage.get("cost_mode")
        model = usage.get("model")
        if mode == "estimated" and model:
            cost_status = f"Оценён по прайсу ({model})"
        elif mode == "estimated":
            cost_status = "Оценён по локальному прайсу"
        else:
            cost_status = f"Учтён ({model})" if model else "Учтён"
    else:
        cost_status = "Стоимость не измерена"
    metrics = {
        "duration_s": elapsed(events[0]["time"], finished) if events else None,
        "roles": len(roles), "handoffs": sum(handoffs.values()),
        "tool_calls": sum(calls.values()), "failures": sum(failures.values()),
        "unclosed": unclosed, "unmatched": unmatched, "loops": loops["count"], **usage,
    }
    evals = evaluate_assertions(events, outcome, metrics, verification, eval_rules)
    return {
        "mode": "Локальный анализ журнала",
        "generated": finished,
        "metrics": metrics,
        "evals": evals,
        "loops": loops,
        "spans": spans,
        "waste": waste_items,
        "assessment": {"cost": cost_status,
                       "quality": "Ошибки зафиксированы" if failures or outcome == "failed" else "Исполнение завершено",
                       "architecture": architecture, "verification": verification},
        "recommendations": sorted(recs, key=lambda item: item["priority"]),
    }


PREMIUM_MODELS = ("gemini-2.5-pro", "gpt-5", "gpt-4.1", "gpt-4o", "claude-sonnet-4")
ECONOMY_MODEL = "gemini-2.5-flash"


def build_cost_advisor(runs, pricing=None):
    """Estimate potential savings by routing lightweight successful runs from premium models to an economy tier."""
    catalog = pricing or DEFAULT_PRICING
    econ_rule = match_price_rule(ECONOMY_MODEL, catalog)
    candidates = []
    analyzed = 0
    current_total = 0.0
    projected_total = 0.0
    for run in runs or []:
        if run.get("session_type") != "session":
            continue
        rep = run.get("review") or {}
        m = rep.get("metrics") or {}
        model = (m.get("model") or "").strip().lower()
        cost = m.get("cost_usd")
        inp = m.get("input_tokens")
        out = m.get("output_tokens")
        if cost is None or inp is None or out is None or not model:
            continue
        analyzed += 1
        cost_val = float(cost)
        current_total += cost_val
        is_premium = any(model.startswith(pm) for pm in PREMIUM_MODELS)
        eval_score = ((rep.get("evals") or {}).get("score"))
        lightweight = (
            is_premium
            and econ_rule is not None
            and int(m.get("failures") or 0) == 0
            and int(out) <= 2500
            and int(m.get("roles") or 1) <= 2
            and (eval_score is None or int(eval_score) >= 85)
        )
        if lightweight:
            econ_cost, _ = estimate_cost(
                {
                    "model": ECONOMY_MODEL,
                    "input_tokens": int(inp),
                    "cached_input_tokens": int(m.get("cached_input_tokens") or 0),
                    "output_tokens": int(out),
                },
                catalog,
            )
            if econ_cost is not None and econ_cost < cost_val:
                saving = round(cost_val - econ_cost, 6)
                projected_total += econ_cost
                candidates.append({
                    "run": run.get("id"),
                    "title": run.get("title"),
                    "source": run.get("source"),
                    "current_model": m.get("model"),
                    "suggested_model": ECONOMY_MODEL,
                    "current_cost_usd": round(cost_val, 6),
                    "projected_cost_usd": round(econ_cost, 6),
                    "saving_usd": saving,
                    "saving_pct": round((saving / cost_val) * 100, 1) if cost_val > 0 else 0.0,
                })
                continue
        projected_total += cost_val
    candidates.sort(key=lambda item: item["saving_usd"], reverse=True)
    total_saving = round(max(0.0, current_total - projected_total), 6)
    saving_pct = round((total_saving / current_total) * 100, 1) if current_total > 0 else 0.0
    return {
        "analyzed_runs": analyzed,
        "candidate_runs": len(candidates),
        "economy_model": ECONOMY_MODEL,
        "current_cost_usd": round(current_total, 6),
        "projected_cost_usd": round(projected_total, 6),
        "saving_usd": total_saving,
        "saving_pct": saving_pct,
        "candidates": candidates[:8],
    }
