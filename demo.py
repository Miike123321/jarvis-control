"""Try Project Cockpit with synthetic data and no account or AI calls."""
import argparse
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from http.server import ThreadingHTTPServer

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8766)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="jarvis-demo-") as raw:
        root = Path(raw)
        os.umask(0o077)
        os.environ["HOME"] = str(root)
        os.environ.pop("JARVIS_SHEET_ID", None)
        import server, project_portfolio, portfolio_discussions, portfolio_preferences, project_bundle
        import devices, ff_control, chrome_cdp
        server.ROOT = root
        server.HOME = root
        server.devices = devices
        server.ff_control = ff_control
        server.chrome_cdp = chrome_cdp
        state = root / ".jarvis-control"; state.mkdir()
        project_portfolio.PATH = state / "project-portfolio.json"
        portfolio_discussions.PATH = state / "project-discussions.json"
        portfolio_preferences.PATH = state / "portfolio-preferences.json"
        project_bundle.BASE = root / ".jarvis-project-workspace"; project_bundle.BASE.mkdir()
        now = datetime.now(timezone.utc).isoformat()
        def write(path, data):
            path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            path.chmod(0o600)
        projects = [
            dict(id="101", name="NOVA · Портал команды", status="Ожидает решения", owner="Владелец продукта", deadline="Уточнить", priority="90", origin="Демонстрация", action="Согласовать границы первого релиза и критерии приёмки.", related="Общий каталог и база знаний"),
            dict(id="102", name="ORBIT · Аналитика", status="В работе", owner="Аналитик", deadline="Уточнить", priority="70", origin="Демонстрация", action="Проверить модель данных и примеры отчётов.", related="Каталог метрик"),
            dict(id="103", name="ATLAS · Сервис заявок", status="Тестирование", owner="PM", deadline="Уточнить", priority="60", origin="Демонстрация", action="Пройти сценарий создания и закрытия заявки.", related="Каталог услуг"),
        ]
        write(project_portfolio.PATH, dict(schema=1, readAt=now, source="", projects=projects))
        write(portfolio_discussions.PATH, {"projects":{"101":{"checklist":[],"waiting":[{"id":"demo_1","what":"Согласовать аудиторию пилота","who":"Владелец продукта","status":"open"}]}}})
        sections = {
          "overview":[{"title":"Что происходит сейчас","body":"Демонстрационные данные. NOVA объединяет запросы и согласования команды в одном пространстве."},{"title":"Цель и границы","body":"Первый релиз: поиск ответов и создание запросов. Пилот и сроки ещё не утверждены."},{"title":"Команда","headers":["Роль","Зона ответственности"],"rows":[["PO","Приоритеты и приёмка"],["BA","Сценарии и требования"],["PM","Этапы и зависимости"]]}],
          "requirements":[{"title":"Требования","headers":["ID","Сценарий","Критерий"],"rows":[["R1","Найти ответ","Показать источник"],["R2","Создать запрос","Подтверждение и статус"]]}],
          "diagrams":[{"title":"Поток запроса","body":"Сотрудник → поиск → подтверждение → специалист → ответ. Пример процесса, не результат реального проекта."}],
          "roadmap":[{"title":"Этапы","headers":["Этап","Статус","Зависимость"],"rows":[["Discovery","Готово","—"],["MVP","Ожидает решения","Утверждение границ"],["Pilot","Запланирован","Приёмка MVP"]]}],
          "presentations":[{"title":"Презентация запуска","body":"Создайте локальный storyboard ниже. Демо не отправляет материалы в облако."}],
          "communications":[{"title":"Коммуникации","body":"Пример: решение о составе пилота ещё не принято. Реальные сообщения не подключены."}],
          "decisions":[{"title":"Главный блокер","body":"Нужно утвердить объём первого релиза и владельца приёмки."},{"title":"Открытые вопросы","headers":["Вопрос","Владелец"],"rows":[["Какой состав пилота?","PO"],["Кто принимает релиз?","PM"]]}],
          "history":[{"title":"История","headers":["Событие","Статус"],"rows":[["Создан проект","Демо"],["Запланировано согласование","Демо"]]}],
        }
        write(project_bundle.BASE / "101.json", dict(project_id="101",verified_at=now,sections=sections,brief="Synthetic demonstration only."))
        class DemoHandler(server.Handler):
            def do_GET(self):
                path = self.path.split("?", 1)[0]
                if path == "/api/setup/status":
                    if not self.valid_host():return self.json(403,{"error":"Local access only"})
                    return self.json(200,{"backendAvailable":True,"backendHealth":{"status":"ok","checkedAt":now},"steps":{}})
                if path=="/api/gateway":
                    if not self.valid_host():return self.json(403,{"error":"Local access only"})
                    return self.json(200,{"online":False,"routes":[],"keys":[],"usage_24h":{},"daily_global":0,"daily_client":0})
                if path in ("/api/devices","/api/freefall","/api/chrome","/api/dify/status","/api/telegram/workspace"):
                    if not self.valid_host():return self.json(403,{"error":"Local access only"})
                    return self.json(200,{"nodes":[],"online":False,"configured":False,"reachable":False})
                return super().do_GET()
            def do_POST(self):
                path=self.path.split("?",1)[0]
                permitted=("/api/projects/preferences","/api/projects/waiting","/api/decisions/create","/api/decisions/resolve","/api/storyboards/create","/api/storyboards/edit","/api/storyboards/append","/api/storyboards/approve","/api/storyboards/plan")
                if path not in permitted:
                    return self.json(403,{"error":"Демо: внешние интеграции и вызовы моделей отключены."})
                return super().do_POST()
        with ThreadingHTTPServer(("127.0.0.1",args.port),DemoHandler) as httpd:
            httpd.journal=server.Journal(state/"state.sqlite",root/"empty-collector")
            print(f"JARVIS demo · http://127.0.0.1:{httpd.server_port}/?project=101#overview · synthetic data, no accounts",flush=True)
            try:httpd.serve_forever()
            except KeyboardInterrupt:pass
if __name__=="__main__":main()
