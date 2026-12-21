"""Editable, project-specific workflow plans and source-backed role reports."""
import copy
from efficiency import REVIEWER, TASK

PROJECT = {
    "id": "coffee-17",
    "title": "№17 · Apollo — ремонт кофемашин Franke",
    "source": "https://chatgpt.com/share/6b2505f9-7e7c-83eb-8c97-f39f928364fe",
    "conversation": "https://chatgpt.com/g/g-p-95b80f31c4448191a0bce3e9653f1db7/c/6b250179-9a28-83eb-8768-55490f0ffa0a",
    "reported": {
        "pm": "Регистрация и планирование проекта",
        "ba": "Бизнес-логика, требования и сценарии",
        "po": "Границы MVP и критерии успеха",
        "architect": "Архитектура Houston, Apollo и email-интеграции",
    },
    "observed": [
        {"resource": "google-drive", "message": "Проверены данные в реестре проектов"},
        {"resource": "trello", "message": "Добавлены метки карточек; прочитаны карточки"},
        {"resource": "google-drive", "message": "В ответе указан созданный паспорт проекта"},
    ],
    "nodes": [
        {"agent": "architect", "x": 38, "y": 142, "task": "Спроектировать интеграцию Houston, Apollo и email"},
        {"agent": "ba", "x": 260, "y": 55, "task": "Уточнить бизнес-логику и сценарии"},
        {"agent": "po", "x": 480, "y": 55, "task": "Определить MVP и критерии успеха"},
        {"agent": "pm", "x": 700, "y": 142, "task": "Вести реестр, паспорт и этапы"},
    ],
    "edges": [
        {"source": "architect", "target": "ba"},
        {"source": "ba", "target": "po"},
        {"source": "po", "target": "pm"},
        {"source": "architect", "target": "pm"},
    ],
    "revision": 0,
}

def default_project():
    return ensure_reviewer(copy.deepcopy(PROJECT))

def ensure_reviewer(plan):
    nodes = plan["nodes"]
    edges = plan["edges"]
    if not any(node["agent"] == REVIEWER for node in nodes):
        right = max((node["x"] for node in nodes), default=0)
        nodes.append({"agent": REVIEWER, "x": min(2400, right + 220), "y": 142, "task": TASK})
    # The audit is the final stage, including workflows with branches or cycles.
    edges[:] = [edge for edge in edges if edge["source"] != REVIEWER]
    incoming = {edge["source"] for edge in edges if edge["target"] == REVIEWER}
    outgoing = {edge["source"] for edge in edges if edge["target"] != REVIEWER}
    regular = {node["agent"] for node in nodes if node["agent"] != REVIEWER}
    for agent in sorted((regular - outgoing or regular) - incoming):
        edges.append({"source": agent, "target": REVIEWER})
    return plan


def validate_plan(data, roles):
    if not isinstance(data, dict):
        raise ValueError("Ожидаются настройки маршрута")
    nodes, edges, revision = (data.get(k) for k in ("nodes", "edges", "revision"))
    if not isinstance(nodes, list) or not isinstance(edges, list) or type(revision) is not int:
        raise ValueError("Проверьте маршрут")
    if not 1 <= len(nodes) <= len(roles) or len(edges) > 90:
        raise ValueError("Некорректное количество ролей или связей")
    clean_nodes = []
    ids = set()
    for n in nodes:
        if not isinstance(n, dict):
            raise ValueError("Некорректная карточка")
        role, x, y, task = (n.get(k) for k in ("agent", "x", "y", "task"))
        if (not isinstance(role, str) or role not in roles or role in ids
                or type(x) is not int or type(y) is not int or not 0 <= x <= 2400 or not 0 <= y <= 1400
                or not isinstance(task, str) or len(task) > 2000):
            raise ValueError("Проверьте карточку агента")
        ids.add(role)
        clean_nodes.append({"agent": role, "x": x, "y": y, "task": task.strip()})
    clean_edges = []
    pairs = set()
    for edge in edges:
        if not isinstance(edge, dict):
            raise ValueError("Некорректная связь")
        source, target = edge.get("source"), edge.get("target")
        if (not isinstance(source, str) or not isinstance(target, str) or source not in ids
                or target not in ids or source == target or (source, target) in pairs):
            raise ValueError("Проверьте отправителя и получателя")
        pairs.add((source, target))
        clean_edges.append({"source": source, "target": target})
    return {"nodes": clean_nodes, "edges": clean_edges, "revision": revision}
