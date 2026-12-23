<div align="center">

# J.A.R.V.I.S. Control

**Локальный центр управления мультиагентной системой, телеметрией, памятью и удалённым MCP-мостом для macOS**

`Python 3.10+` · `Zero External Deps (core)` · `SQLite (local)` · `MCP Streamable HTTP` · `Tailscale Funnel` · `MIT License`

</div>

## Project Cockpit — a local AI workspace for PMs and POs

**One project. One workspace. One conversation.**
Manage the next action, blockers, requirements, decisions, diagrams, roadmap, presentations, and history without leaving the project. JARVIS keeps the discussion and its project context alongside the materials.

![Project Cockpit — fictional demo workspace](docs/project-cockpit.png)

### Try the interactive demo
```bash
git clone https://github.com/Miike123321/jarvis-control.git
cd jarvis-control
python3 demo.py
```
Open **http://127.0.0.1:8766/**. No subscription, account, token, API key, or production data is needed to explore the demo. It includes an explicitly fictional portfolio; it blocks model calls and external writes.

### What's new — Harness+ / Friday

- **Project Cockpit:** a project-specific workspace with an always-available chat, requirements, decisions, diagrams, roadmap, presentations and history.
- **Friday Offline Mode:** local Qwen inference on Apple Silicon with network access denied at the inference process. Read cached project materials, discuss a project, save and revise a local decision, task, note or document, then hand it over for review when connected. Nothing publishes automatically. Explicit revision-scoped handoff to Codex and Gemini links the review result back to the local draft.
- **AUTO routing:** exact saved fields cost no model call; routine questions can use Friday; complex deliverables use an official subscription CLI. Only prior AUTO answers may travel to online model context automatically; explicit offline drafts remain local until selected for review. Per-provider shared execution leases and actual usage metadata cover built-in CLI calls.
- **New project intake:** one brief, durable Architect → BA/PO → PM → artifacts → independent review → owner approval; explicit registration can be queued to a separately configured authorized connector worker.
- **Anti-Slop Gate:** deterministic validation, opposite-provider high-effort review, one repair attempt, explicit approval. If quota or review is unavailable the proposal is blocked, not silently approved.
- **Gateway:** personal loopback text-only OpenAI-compatible endpoint, scoped revocable local keys, rate limits, idempotency, and a 30% subscription reserve. Uses official Codex and Antigravity CLI routes; no paid API fallback.
- **Watch:** optional local event listener for explicitly allowlisted Telegram work chats; deduplication, pause, private review queue and separate user-authorized delivery. It never replies to a work group.
- **Harness journal:** persistent queues, fenced leases, recovery of accepted unstarted jobs, and a visible uncertain-result state rather than blind retries.
- **Artifacts:** real editable PPTX/DOCX from approved revisions. Optional Google Drive save uses official Desktop OAuth or an explicit private connector-worker handoff. Existing source files are not overwritten.

The core and safe demo run without model credentials. The local model, paid-included subscription CLIs, Telegram sessions, Drive credentials and any external connector worker are independently configured by the operator. A local API key issued by Gateway is not an OpenAI/Google key. The **cloud operations queue is an adapter contract**: a separately configured authorized connector worker must claim and verify the requested operation; installation by itself does not connect Drive or Miro. Supported requests are explicit priority edits, source refresh, approved artifact import, registration of an approved new project, exact reviewed text append, precise Trello stage transition and a new reviewed Miro diagram copy. All are bounded and revision-checked.

Read [Friday offline setup](FRIDAY_OFFLINE.md), [Watch](WATCH_RUNTIME.md), [artifact export](ARTIFACT_EXPORT.md), [quality control](QUALITY_RUNTIME.md), [UX guide](UX_GUIDE.md), and [setup](SETUP_WIZARD.md).

**Privacy:** the public tree contains code and synthetic examples only. Keep your real registry, source previews, credentials and local databases outside Git. The app binds to loopback; don't expose it directly to the internet. Configure integrations yourself.

## Зачем нужен J.A.R.V.I.S. Control

Когда с задачами одновременно работают несколько ИИ-ассистентов (**Gemini**, **ChatGPT**, **Claude**) и локальные скрипты, быстро теряется контроль: кто что запустил, сколько токенов и денег ушло, какие файлы изменились, где произошёл сбой и как передать контекст следующему агенту без потери смысла.

**J.A.R.V.I.S. Control** решает эти задачи в одном локальном веб-приложении на `http://127.0.0.1:8765/` без тяжёлых фреймворков и облачных баз данных:

- **Единый журнал запусков (SQLite)** — хранит историю всех сессий, передач (`handoff`), вызовов навыков/плагинов и ошибок на вашем компьютере.
- **Интерактивная схема маршрутов** — визуализирует, как задачи переходят между ролями (Architect, BA, Researcher, PM/PO, Secretary, Analyst, IT, Efficiency Auditor).
- **Efficiency Auditor** — после каждого запуска автоматически проверяет длительность, петли, ошибки, токены, стоимость и соответствие eval-правилам (локально на Python, без лишних вызовов LLM).
- **Двухуровневая память (SSD + RAM)** — отделяет долговременные документы (Google Docs / Sheets / Trello) от горячего рабочего контекста в **Obsidian-RAM** для мгновенной передачи эстафеты между моделями.
- **Удалённое управление через MCP** — позволяет подключать внешние ИИ-клиенты по защищённому `Tailscale Funnel` (Streamable HTTP) и выполнять задачи на нескольких машинах (MacBook Air, MacBook Pro, Windows, Linux) с защитой от опасных команд (`needs_approval`).
- **Автоматизация браузера и Mac** — изолированный **Chrome CDP** через Playwright (pipe, без открытых TCP-портов) и интеграция с **Freefall** для действий на экране.

## Архитектура системы

```mermaid
flowchart TB
    subgraph Clients["ИИ-клиенты и триггеры"]
        G["Gemini / ChatGPT / Claude"]
        M["Мобильный клиент<br/>(Google Sheets + Apps Script)"]
        MB["macOS Menu Bar<br/>(JARVISMenu.swift)"]
    end

    subgraph Edge["Защищённый контур"]
        TF["Tailscale Funnel (HTTPS)"]
        MCP["Remote Bridge & MCP Server<br/>(remote_bridge.py)"]
        OBS["MCP Stdio Proxy<br/>(mcp_observer.py)"]
    end

    subgraph Core["Ядро J.A.R.V.I.S. Control (127.0.0.1:8765)"]
        SRV["server.py<br/>HTTP API + UI + маршруты"]
        TEL["telemetry.py<br/>CLI / прямой SQLite"]
        EFF["efficiency.py<br/>Efficiency Auditor + redaction"]
        WF["workflows.py<br/>Планы и графы"]
        DB[("state.sqlite<br/>Локальный журнал")]
    end

    subgraph Memory["Двухуровневая память"]
        RAM["Obsidian-RAM<br/>(ram_writer.py + context_slice.py)"]
        SSD["Cloud SSD<br/>(Docs / Sheets / Trello)"]
    end

    subgraph Executors["Исполнители и устройства"]
        CDP["Chrome CDP<br/>(chrome_cdp.py)"]
        FF["Freefall GUI<br/>(ff_control.py)"]
        DEV["Удалённые узлы по SSH<br/>(devices.py + device_probe.py)"]
    end

    G -->|Streamable HTTP| TF --> MCP --> SRV
    G -.->|stdio MCP| OBS --> DB
    M -->|Bearer token| TF
    MB --> SRV
    TEL --> DB
    SRV <--> DB
    SRV --> EFF --> DB
    SRV --> WF
    SRV <--> RAM
    RAM -.->|синхронизация| SSD
    SRV --> CDP
    SRV --> FF
    SRV --> DEV
```

## Карта модулей: что, зачем и для чего

### Ядро и интерфейс

| Файл | Зачем нужен | Что делает внутри |
| --- | --- | --- |
| `server.py` | Главный сервер панели управления | Поднимает локальный HTTP-сервер на `127.0.0.1:8765`, обслуживает REST API, MCP-эндпоинты, веб-интерфейс и транзакции SQLite. |
| `index.html`, `style.css` | Интерфейс панели | Вкладки запусков, устройств, Chrome CDP, Freefall, профилей агентов, аудита эффективности, поиска и командной палитры (`⌘K`). |
| `app.js` | Логика фронтенда | Рендерит ленту запусков, фильтрацию по источникам (`Gemini`, `ChatGPT`, `Claude`), диффы, поиск, настройки и карточки обновлений. |
| `workflow.js` | Интерактивная карта системы | Рисует граф агентов, связей `handoff`, «Общую схему» и инспектор «Паспорт модуля» с описанием ролей и инструментов. |
| `workflows.py` | Хранилище маршрутов | Управляет редактируемыми проектно-специфичными маршрутами, ревизиями и отчётами ролей. |

### Телеметрия, аудит и наблюдаемость

| Файл | Зачем нужен | Что делает внутри |
| --- | --- | --- |
| `telemetry.py` | Публикация событий из любых агентов | CLI для отправки событий по HTTP (`POST /api/events`) или напрямую в SQLite (`--direct`) без сетевых запросов. Поддерживает передачу токенов, стоимости и `--payload`. |
| `efficiency.py` | Локальный аудитор качества и затрат | Автоматически срабатывает на `run_finished`/`run_failed`: редактирует секреты, ищет циклы, строит flamegraph-спаны, проверяет eval-правила и считает метрики. |
| `mcp_observer.py` | Прозрачный прокси для MCP | Оборачивает любой `stdio` MCP-сервер и автоматически логирует каждый вызов инструмента в локальную `state.sqlite`. |

### Память (Obsidian-RAM)

| Файл | Зачем нужен | Что делает внутри |
| --- | --- | --- |
| `ram_writer.py` | Запись горячего контекста | Сохраняет свежие итоги и слепки сессий в локальное хранилище Markdown (`Obsidian-RAM`) для быстрого handoff между разными ИИ. |
| `context_slice.py` | Выборочный срез контекста | Читает только релевантные заметки задачи из `Obsidian-RAM` и проверяет их свежесть, чтобы не перегружать контекстное окно LLM. |

### Удалённое управление и мультидевайс

| Файл | Зачем нужен | Что делает внутри |
| --- | --- | --- |
| `remote_bridge.py` | Удалённый мост и MCP-сервер | Реализует Streamable HTTP MCP (JSON-RPC 2.0) с инструментами `jarvis_list_devices`, `jarvis_run_task`, `jarvis_get_task`, `jarvis_list_tasks` и защитой опасных команд (`needs_approval`). |
| `devices.py` | Реестр и выбор устройств | Управляет списком узлов (Air / Pro / Office Windows / Hetzner Linux) из `.jarvis-control/devices.json` и выбирает доступное устройство. |
| `device_probe.py` | Диагностика удалённых узлов | Выполняет одиночную проверку по SSH через `stdin` без установки постоянных демонов на удалённой машине. |
| `remote_sheets_bridge.gs` | Мост с телефона | Google Apps Script, превращающий Google Таблицу в очередь команд для отправки задач на домашний Mac через Tailscale Funnel. |

### Автоматизация браузера и рабочего стола

| Файл | Зачем нужен | Что делает внутри |
| --- | --- | --- |
| `chrome_cdp.py`, `chrome-panel.js`, `cdp-requirements.txt` | Изолированное управление Chrome | Запускает отдельный профиль Chrome через Playwright по pipe (без TCP debug-порта) и принимает JSON-команды по локальному сокету (`control.sock`). Подробнее — в [CHROME_CDP.md](CHROME_CDP.md). |
| `ff_control.py`, `ff.js` | Управление экраном macOS | Интеграция с Freefall для контролируемых действий мышью и клавиатурой с обязательным подтверждением. Подробнее — в [DEVICES.md](DEVICES.md). |

### Запуск, автозагрузка и macOS Menu Bar

| Файл | Зачем нужен | Что делает внутри |
| --- | --- | --- |
| `start.command`, `restart.command` | Ручной запуск / перезапуск | Удобные скрипты запуска двойным кликом в Finder. |
| `install_autostart.command` | Автозапуск при входе | Создаёт LaunchAgent `local.jarvis.control.plist` и регистрирует его через `launchctl`. |
| `start_tunnel.command` | Поднятие Tailscale Funnel | Проверяет токен и публикует локальный мост через постоянный HTTPS-адрес Tailscale. |
| `deploy_macbook_pro.command` | Развёртывание второго Mac | Автоматически настраивает второй узел (например, MacBook Pro) как удалённый MCP-коннектор с генерацией токена. |
| `menubar/JARVISMenu.swift` | Иконка в верхнем меню macOS | Нативное мини-приложение (`NSStatusItem`) для быстрого открытия панели, вкладок устройств/Chrome/агентов и перезапуска сервера. |

## Быстрый старт

### Требования

- **macOS** (основной сценарий; ядро `server.py` работает везде, где есть Python 3.10+)
- **Python 3.10+** (ядро использует стандартную библиотеку, внешние пакеты нужны только для Chrome CDP)
- Опционально: **Tailscale** (для удалённого MCP), **Google Chrome + Playwright** (для CDP), **Xcode Command Line Tools** (для сборки `JARVISMenu.swift`)

### 1. Запуск панели (обычный режим, без демонстрационных данных)

```bash
python3 server.py
```

Чтобы подключить собственный реестр Google Sheets, задайте переменные окружения `JARVIS_SHEET_ID` и при необходимости `JARVIS_SHEET_RANGE`, настройте Google Application Default Credentials с доступом только на чтение и нажмите «Обновить из Google». Без настроенного источника портфель пуст; демо запускается отдельно. Формат реестра: ID, имя, источник задачи, приёмка, статус, дедлайн, ссылка на паспорт, приоритет, заметка (A:I). Превью и срезы хранятся в `~/.jarvis-project-workspace/`, никогда не коммитятся.


После запуска откройте в браузере `http://127.0.0.1:8765/`. На macOS также можно запускать `start.command` двойным кликом в Finder.

### 2. Отправка первого события телеметрии

```bash
python3 telemetry.py event demo-run-001 run_started "Тестовый запуск" --source Gemini
python3 telemetry.py event demo-run-001 agent_started "Анализ задачи" --agent architect
python3 telemetry.py event demo-run-001 run_finished "Готово" --verification "Результат проверен"
```

Для работы без HTTP-запросов (напрямую в локальный файл SQLite) добавьте флаг `--direct`.

### 3. Подключение Chrome CDP (опционально)

```bash
python3 -m venv ../.jarvis-control/cdp-env
../.jarvis-control/cdp-env/bin/python -m pip install -r cdp-requirements.txt
```

Подробная инструкция и список JSON-команд находятся в [CHROME_CDP.md](CHROME_CDP.md).

### 4. Подключение удалённых устройств (опционально)

Создайте файл `../.jarvis-control/devices.json` рядом с `state.sqlite`, используя проверенные SSH-псевдонимы без паролей и ключей:

```json
{
  "pro": "jarvis-pro",
  "office": "jarvis-office",
  "hetzner": "jarvis-server"
}
```

Подробнее — в [DEVICES.md](DEVICES.md).

### 5. Удалённый MCP через Tailscale Funnel (опционально)

Запустите `start_tunnel.command` — скрипт создаст приватный токен в `../.jarvis-control/remote_token.txt` (права `600`) и покажет HTTPS URL вида:

```
https://<your-node>.tailXXXX.ts.net/mcp/<TOKEN>
```

## Основные API и MCP-эндпоинты

| Маршрут | Назначение |
| --- | --- |
| `GET /api/state` | Полное состояние панели: запуски, события, профили, маршруты |
| `POST /api/events` | Приём телеметрии от локальных и внешних исполнителей |
| `GET /api/audit` · `GET /api/health` | Результаты Efficiency Auditor и индекс здоровья системы |
| `GET /api/cost-advisor` · `/api/pricing` | Советник по стоимости моделей и таблица тарифов |
| `GET /api/eval-rules` · `/api/failures/resolve` | Правила самопроверки и журнал сбоев |
| `GET /api/skills/versions` · `/api/skills/diff` | Реестр версий навыков и сравнение изменений |
| `POST /api/ram/save` · `GET /api/handoff/` | Запись в Obsidian-RAM и пакет передачи контекста между ИИ |
| `GET /api/devices` · `/api/chrome` · `/api/freefall` | Состояние устройств, Chrome CDP и Freefall |
| `GET /api/remote/info` · `/api/remote/tasks` | Очередь удалённых задач (защищено Bearer-токеном) |
| `POST /mcp` · `POST /mcp/<token>` | MCP Streamable HTTP (JSON-RPC 2.0) для внешних ИИ-клиентов |

## Принципы безопасности

- **Loopback по умолчанию** — основной сервер слушает только `127.0.0.1:8765`.
- **Нет секретов в репозитории** — база `state.sqlite`, токены (`remote_token.txt`), список хостов (`devices.json`) и профиль Chrome хранятся вне репозитория в `.jarvis-control/` и исключены через `.gitignore`.
- **Редактирование секретов** — `efficiency.py` автоматически скрывает шаблоны ключей и токенов перед записью в отчёты аудита.
- **Подтверждение опасных команд** — `remote_bridge.py` переводит потенциально разрушительные действия в статус `needs_approval`.
- **Изолированный браузер** — Chrome CDP работает в отдельном профиле через pipe без открытого TCP debug-порта и ограничивает интерактивные команды HTTPS-вкладками.

<!-- AUTO-INVENTORY:START -->
## Актуальный состав сборки (автообновление: 2026-12-21)

Автоматически синхронизировано модулей Python: **12** · маршрутов API/MCP: **31**.

| Python-модуль | Строк | Назначение |
| --- | ---: | --- |
| `chrome_cdp.py` | 155 | JARVIS Chrome controller. JSON stdin for local agents, no TCP debugging. |
| `context_slice.py` | 125 | Selective task-context slicer and freshness verifier for Obsidian-RAM (Tedd pattern). |
| `device_probe.py` | 39 | Single request over SSH stdin. No listener or persistent service. |
| `devices.py` | 89 | — |
| `efficiency.py` | 594 | Evidence-based final review, secret redaction, loop detection, flamegraph spans, and eval assertions. |
| `ff_control.py` | 102 | — |
| `mcp_observer.py` | 145 | Transparent stdio MCP proxy that logs every tool call to local J.A.R.V.I.S. Control SQLite. |
| `ram_writer.py` | 106 | — |
| `remote_bridge.py` | 474 | Remote Bridge & Remote MCP (JSON-RPC 2.0) for J.A.R.V.I.S. Control. |
| `server.py` | 1477 | Local J.A.R.V.I.S. control panel and runtime event journal. |
| `telemetry.py` | 124 | Publish J.A.R.V.I.S. events from another authorized executor (HTTP or direct local SQLite). |
| `workflows.py` | 86 | Editable, project-specific workflow plans and source-backed role reports. |

<!-- AUTO-INVENTORY:END -->

## Лицензия

Проект распространяется под лицензией [MIT](LICENSE).

### Local Gateway routes
- `codex/agent`: official subscribed Codex CLI.
- `gemini/agent`: official subscribed Gemini CLI.
- `friday/agent`: network-denied local Qwen, no model API or subscription usage. Select the exact Friday scope when issuing a local client key. All routes are text-only, loopback, bounded and do not load your project/Telegram context automatically.

### Live HUD, shared inference and executable roles
On the home page, click the original animated gold JARVIS core to unfold live module cards, connections and local plugin catalogs. The System page includes the real versioned role editor, health and quota checks, source OAuth read checks, and an archive of the old static graph. The local Qwen worker serves Watch, Friday, project offline and Gateway through one network-denied model process; no model keys. Direct Sheets and Docs source reading requires separate read-only Google consent; other Drive sources still use approved connectors. Read [Qwen worker](QWEN_WORKER.md), [role workflow](ROLE_WORKFLOW.md), [source permissions](SOURCE_READ.md), and [automatic efficiency](EFFICIENCY_AUTO.md). Configuration/catalog presence is not live tool access.

### Project checklist + 3D HUD
Feature-enabled project workspaces include a persisted checklist with owner edits, source references, acceptance and separate requirement/implementation statuses, plus a design tab populated from existing source blocks. Exact local chat actions execute directly; approved source refreshes go through an explicit worker. The animated spherical HUD now uses a true perspective-projected 3D mesh with depth, and shows local work separately from fresh Dot work metadata. See [checklist and live HUD](PROJECT_CHECKLIST.md).
