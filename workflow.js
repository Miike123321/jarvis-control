"use strict";

let graphSelection = "system";
let inspectedRole = null;
let panState;
let graphZoom = 1;
let didInitialFit = false;
let boardSize = {width: 1080, height: 895};
let viewMode = "graph";
let flameMetric = "time";
let liveWindowMin = 15;

const nodeWidth = 206;
const defaultNodeHeight = 104;
const svgNS = "http://www.w3.org/2000/svg";
const svg = (tag, attrs) => {
  const el = document.createElementNS(svgNS, tag);
  for (const [key, value] of Object.entries(attrs)) el.setAttribute(key, value);
  return el;
};

function latestSessionRun() {
  const runs = data?.runs || [];
  const sessions = runs.filter(r => typeof runSessionType === "function" ? runSessionType(r) === "session" : true);
  return runs.find(r => r.id === selectedRun) || sessions[0] || runs[0] || null;
}

function activeRunForGraph() {
  if (graphSelection === "system") return latestSessionRun();
  return data?.runs?.find(run => run.id === graphSelection) || latestSessionRun();
}

function applyZoom(next) {
  graphZoom = Math.max(0.5, Math.min(1.8, Math.round(next * 100) / 100));
  const board = find("#workflow-board");
  const canvas = find("#workflow-canvas");
  if (!board || !canvas) return;
  board.style.transform = "scale(" + graphZoom + ")";
  canvas.style.width = Math.round(boardSize.width * graphZoom) + "px";
  canvas.style.height = Math.round(boardSize.height * graphZoom) + "px";
  const reset = find("#workflow-zoom-reset");
  if (reset) reset.textContent = Math.round(graphZoom * 100) + "%";
}

function fitGraph() {
  const scroll = find("#workflow-scroll");
  if (!scroll || !boardSize.width) return;
  const availW = Math.max(320, scroll.clientWidth - 20);
  const scale = Math.min(1, availW / boardSize.width);
  applyZoom(scale);
  scroll.scrollLeft = 0;
  scroll.scrollTop = 0;
}

function collectNodeTools(run) {
  const byAgent = new Map();
  if (!run) return byAgent;
  const activeSet = new Set(run.active.filter(([kind]) => kind !== "agent")
    .map(([kind, agent, resource]) => agent + ":" + kind + ":" + resource));
  for (const event of run.events) {
    if (!event.agent || !/^(skill|plugin)_/.test(event.kind) || !event.resource) continue;
    const kind = event.kind.split("_")[0];
    const key = kind + ":" + event.resource;
    const tools = byAgent.get(event.agent) || new Map();
    const label = kind === "plugin" ? (data.plugins[event.resource]?.[0] || event.resource) : (data.skills[event.resource] || event.resource);
    const entry = tools.get(key) || {kind, resource: event.resource, label, count: 0, state: "done"};
    if (event.kind.endsWith("_started")) entry.count += 1;
    if (event.kind.endsWith("_failed")) entry.state = "failed";
    else if (activeSet.has(event.agent + ":" + key)) entry.state = "running";
    else if (entry.state !== "failed") entry.state = "done";
    tools.set(key, entry);
    byAgent.set(event.agent, tools);
  }
  return byAgent;
}

function agoLabel(ts) {
  if (!ts) return "";
  const diffSec = Math.max(0, Math.round((Date.now() - ts) / 1000));
  if (diffSec < 60) return "сейчас";
  const diffMin = Math.round(diffSec / 60);
  if (diffMin < 60) return diffMin + "м назад";
  const diffH = Math.round(diffMin / 60);
  return diffH + "ч назад";
}

function windowLabel(min) {
  if (min >= 1440) return "24 ч";
  return min + " мин";
}

function computeRecentActivity(windowMinutes = liveWindowMin) {
  const now = Date.now();
  const cutoff = now - windowMinutes * 60_000;
  const stats = new Map();
  const activeRoles = new Set();
  const activeExecutors = new Set();
  let totalEvents = 0;
  let runningRuns = 0;

  const ensure = (id) => {
    let s = stats.get(id);
    if (!s) {
      s = {count: 0, lastTs: 0, lastLabel: "", running: false, events: [], sources: new Set()};
      stats.set(id, s);
    }
    return s;
  };

  const touch = (id, evTs, isRunning, evMeta) => {
    const s = ensure(id);
    s.count += 1;
    if (evTs >= s.lastTs) { s.lastTs = evTs; s.lastLabel = evMeta.message || ""; }
    if (isRunning) s.running = true;
    if (evMeta.source) s.sources.add(evMeta.source);
    if (s.events.length < 20) s.events.push(evMeta);
  };

  for (const run of (data?.runs || [])) {
    const runRunning = run.status === "running";
    const runHay = (run.id || "") + " " + (run.source || "") + " " + (run.title || "");
    const runIsClaude = /claude/i.test(runHay);
    const runIsChatgpt = /chatgpt|gpt|codex/i.test(runHay);
    const runIsGemini = /gemini/i.test(runHay);
    const runIsCollector = run.source === "Mac Collector" || (run.id || "").startsWith("collector-");
    const runIsFreefall = run.source === "Freefall";
    const runIsCdp = run.source === "Chrome CDP";

    let runTouched = false;
    for (const ev of (run.events || [])) {
      const evTs = Date.parse(ev.time);
      const inWindow = Number.isFinite(evTs) && evTs >= cutoff && evTs <= now + 60_000;
      if (!inWindow && !runRunning) continue;
      runTouched = true;
      totalEvents += 1;

      const evMeta = {
        runId: run.id,
        source: run.source || "ИИ",
        time: ev.time,
        ts: Number.isFinite(evTs) ? evTs : now,
        kind: ev.kind,
        agent: ev.agent,
        target: ev.target,
        resource: ev.resource,
        message: ev.message || ev.kind
      };
      const text = ((ev.resource || "") + " " + (ev.message || "") + " " + (run.title || "") + " " + (run.id || "")).toLowerCase();

      touch("owner", evMeta.ts, runRunning, evMeta);
      touch("control", evMeta.ts, runRunning, evMeta);
      touch("server", evMeta.ts, runRunning, evMeta);
      touch("telemetry", evMeta.ts, runRunning, evMeta);
      touch("sqlite", evMeta.ts, runRunning, evMeta);
      touch("ui", evMeta.ts, false, evMeta);

      if (runIsClaude) { touch("claude", evMeta.ts, runRunning, evMeta); activeExecutors.add("Claude"); }
      if (runIsChatgpt) { touch("chatgpt", evMeta.ts, runRunning, evMeta); activeExecutors.add("ChatGPT"); }
      if (runIsGemini) { touch("gemini", evMeta.ts, runRunning, evMeta); activeExecutors.add("Gemini"); }

      if (ev.agent || ev.kind === "handoff" || /^(agent|skill)_/.test(ev.kind || "")) {
        touch("roles", evMeta.ts, runRunning, evMeta);
        if (ev.agent && ev.agent !== "optimizer") activeRoles.add(ev.agent.toUpperCase());
      }
      if (ev.agent === "optimizer" || /^(run_finished|run_failed|agent_failed|plugin_failed)$/.test(ev.kind || "")) {
        touch("efficiency", evMeta.ts, false, evMeta);
      }
      if (ev.kind === "run_finished" || ev.kind === "run_failed") {
        touch("result", evMeta.ts, false, evMeta);
      }
      if (ev.kind === "handoff" || /remote-mcp|remote-desktop|desktop-commander|tailscale|handoff|latest\.md|push/.test(text)) {
        touch("handoff_push", evMeta.ts, runRunning, evMeta);
      }
      if (/obsidian-hybrid|hybrid-search|context_slice|\bmcp\b|поиск/.test(text)) {
        touch("observer", evMeta.ts, runRunning, evMeta);
      }
      if (runIsCollector || ev.agent === "telegramm" || /telegram|collector/.test(text)) {
        touch("collector", evMeta.ts, runRunning, evMeta);
      }
      if (/obsidian|\bram\b|latest\.md|оперативн/.test(text)) {
        touch("obsidian", evMeta.ts, runRunning, evMeta);
      }
      if (/google-drive|google_drive|google-docs|google_docs|google-sheets|google_sheets|\bdocs\b|\bsheets\b|\bdrive\b|паспорт|реестр|\bтз\b|\bssd\b|облачн/.test(text)) {
        touch("gdrive", evMeta.ts, runRunning, evMeta);
      }
      if (/\bmiro\b|миро/.test(text)) {
        touch("miro", evMeta.ts, runRunning, evMeta);
      }
      if (/\btrello\b|трелло/.test(text)) {
        touch("trello", evMeta.ts, runRunning, evMeta);
      }
      if (runIsFreefall || /freefall/.test(text)) {
        touch("freefall", evMeta.ts, runRunning, evMeta);
      }
      if (runIsCdp || /chrome-cdp|\bcdp\b/.test(text)) {
        touch("cdp", evMeta.ts, runRunning, evMeta);
      }
      if (/remote-desktop|desktop-commander|remote-mcp|macbook|\bair\b|\bpro\b|hetzner|устройств/.test(text)) {
        touch("devices", evMeta.ts, runRunning, evMeta);
      }
    }
    if (runRunning && runTouched) runningRuns += 1;
  }

  for (const s of stats.values()) {
    s.events.sort((a, b) => b.ts - a.ts);
  }
  return {
    stats,
    activeRoles: [...activeRoles],
    activeExecutors: [...activeExecutors],
    totalEvents,
    runningRuns,
    windowMinutes
  };
}

function systemArchitectureGraph() {
  const runs = data?.runs || [];
  const sessions = runs.filter(r => typeof runSessionType === "function" ? runSessionType(r) === "session" : true);
  const cmdCount = runs.length - sessions.length;
  const profilesCount = (data?.profiles || []).length;
  const enabledProfiles = (data?.profiles || []).filter(p => p.enabled).length;
  const evalCount = Object.keys(data?.eval_rules || {}).length;
  const enabledEvalCount = Object.values(data?.eval_rules || {}).filter(r => r.enabled).length;
  const skillsCount = (data?.skill_registry || []).length;
  const health = data?.health || null;
  const healthScore = health && health.score != null ? Math.round(health.score) : null;
  const recurringFailures = health?.recurring_failures?.length || 0;
  const costAdvisor = data?.cost_advisor || null;
  const notifOn = Boolean(data?.settings?.macos_notifications);
  const latest = data?.collector?.latest;
  const collectorState = latest ? (latest.checked_chats + "/" + data.collector.expected + " чатов") : "Нет данных";
  const countBy = (fn) => sessions.filter(fn).length;
  const claudeCount = countBy(r => /claude/i.test(r.id + " " + r.source + " " + r.title));
  const chatgptCount = countBy(r => /chatgpt|gpt|codex/i.test(r.id + " " + r.source));
  const geminiCount = countBy(r => /gemini/i.test(r.id + " " + r.source));

  const activity = computeRecentActivity(liveWindowMin);
  const hasAnyLive = activity.totalEvents > 0;
  const badgeFor = (id) => {
    const s = activity.stats.get(id);
    if (!s) return "";
    if (id === "roles" && activity.activeRoles.length) {
      return "● " + activity.activeRoles.slice(0, 4).join(", ") + (activity.activeRoles.length > 4 ? " +" + (activity.activeRoles.length - 4) : "");
    }
    const prefix = s.running ? "● В работе" : ("● " + agoLabel(s.lastTs));
    return s.count > 1 ? (prefix + " · " + s.count + " соб.") : prefix;
  };

  const rawNodes = [
    // Row 1: Owner
    {agent: "owner", name: "Владелец", initials: "VW", role: "Постановка задач и приёмка", x: 440, y: 28, w: 200, h: 48, style: "slate",
      what: "Вы — главный руководитель всей системы J.A.R.V.I.S.",
      why: "Чтобы все ИИ-помощники работали по вашим правилам, а вы видели итог в одном окне.",
      does: [
        "Ставите задачи с Mac или с телефона в Claude, ChatGPT или Gemini",
        "Принимаете результаты, подтверждаете опасные команды и включаете/выключаете роли"
      ],
      manual: "Да — вы задаёте цели и принимаете решения."
    },

    // Row 2: AI Executors
    {agent: "claude", name: "Claude Desktop", initials: "CL", role: "ИИ-исполнитель (Mac и телефон)", x: 140, y: 118, w: 210, h: 48, style: "slate",
      state: claudeCount ? (claudeCount + " сессий") : "Подключён",
      what: "ИИ-помощник Claude на вашем Mac и в мобильном приложении.",
      why: "Силён в разборе кода, сложных текстов и работе с локальными файлами.",
      does: [
        "Выполняет задачи на Mac и записывает итог в общий журнал J.A.R.V.I.S.",
        "С телефона умеет напрямую запускать команды на устройствах через Tailscale Funnel (/mcp)"
      ],
      manual: "Да — общаетесь с ним в чате, отчёты в панель попадают сами."
    },
    {agent: "chatgpt", name: "ChatGPT", initials: "CG", role: "ИИ-исполнитель и оркестратор", x: 435, y: 118, w: 210, h: 48, style: "slate",
      state: chatgptCount ? (chatgptCount + " сессий") : "Активен",
      what: "ИИ-помощник ChatGPT (веб, Mac и телефон).",
      why: "Удобен для планирования, координации ролей, ревью и работы через коннекторы.",
      does: [
        "Синхронизирует контекст с Gemini и Claude через Obsidian-RAM и Google Drive",
        "С телефона может вызывать устройства J.A.R.V.I.S. через защищённый вход /mcp"
      ],
      manual: "Да — общаетесь в чате; переключение на другой ИИ идёт через кнопку Handoff."
    },
    {agent: "gemini", name: "Gemini", initials: "GM", role: "ИИ-исполнитель Google", x: 730, y: 118, w: 210, h: 48, style: "slate",
      state: geminiCount + " сессий",
      what: "Основной ИИ-исполнитель с глубоким доступом к Google Workspace и локальному Mac.",
      why: "Делает одновременно работу в Docs/Sheets/Gmail/Calendar и правки кода на компьютере.",
      does: [
        "Ведёт доработки J.A.R.V.I.S. Control, ищет апгрейды на GitHub, собирает ТЗ и отчёты",
        "После каждой сессии сам записывает подробный отчёт «Что сделано и обновлено» в базу"
      ],
      manual: "Да — ставите задачи в чате (с Mac и с телефона напрямую через Remote MCP на Air и Pro)."
    },

    // Row 3: Central Entry
    {agent: "control", name: "J.A.R.V.I.S. Control", initials: "JC", role: "Единый центр управления", x: 405, y: 212, w: 270, h: 52, style: "blue",
      what: "Главный пульт управления всеми вашими ИИ-агентами на Mac.",
      why: "Чтобы не искать по разным чатам, кто что сделал, сколько это стоило и где произошёл сбой.",
      does: [
        "Открывается локально в браузере по адресу http://127.0.0.1:8765/",
        "Объединяет в одном месте: общую схему, журнал сессий, здоровье системы, советы по экономии и устройства"
      ],
      manual: "Да — ваш главный экран контроля и приёмки работы."
    },

    // Row 4: Core
    {agent: "ui", name: "Дашборд · ⌘K · Diff", initials: "UI", role: "Экран панели в браузере", x: 60, y: 310, w: 205, h: 48, style: "slate",
      what: "Визуальная оболочка панели (то, что вы сейчас видите на экране).",
      why: "Даёт быстрый обзор работы без копания в файлах и терминале.",
      does: [
        "Показывает общую схему, карточку «Что сделано и обновлено», сравнение двух прогонов (Run Diff) и поиск по истории",
        "Быстрая палитра команд ⌘K, кнопка передачи контекста «📋 В другой ИИ» и тумблер 🔔 уведомлений"
      ],
      manual: "Да — основной интерфейс для ежедневного просмотра и демонстрации."
    },
    {agent: "server", name: "server.py · API", initials: "SV", role: "Главный диспетчер (порт 8765)", x: 405, y: 308, w: 270, h: 52, style: "router",
      what: "Локальный сервер — «мозговой центр» и распределительный щиток панели.",
      why: "Связывает браузер, базу данных, аудит, телефон и все устройства в единую систему.",
      does: [
        "Отдаёт данные в браузер и принимает новые отчёты от ИИ",
        "Принимает защищённые команды с телефона (/mcp и /api/remote/tasks) строго по секретному токену"
      ],
      manual: "Нет — работает в фоне; при обновлениях перезапускается через restart.command."
    },
    {agent: "observer", name: "MCP · Hybrid Search", initials: "MX", role: "Умный поиск и срез контекста", x: 815, y: 310, w: 205, h: 48, style: "slate",
      what: "Поисковый помощник по вашей оперативной памяти (Obsidian-RAM).",
      why: "Чтобы ИИ не читали десятки заметок целиком, а мгновенно находили нужный абзац и экономили токены.",
      does: [
        "Локальный гибридный поиск (obsidian-hybrid-search) ищет по смыслу и ключевым словам прямо на Mac без интернета",
        "Нарезает короткий контекст по проекту (context_slice) и отслеживает вызовы инструментов"
      ],
      manual: "Нет — ИИ используют его автоматически при входе в контекст."
    },

    // Row 5: Middle spine
    {agent: "telemetry", name: "telemetry.py · CLI", initials: "TL", role: "Бортовой самописец («чёрный ящик»)", x: 60, y: 406, w: 205, h: 48, style: "router",
      what: "Бортовой самописец системы — утилита записи отчётов в журнал.",
      why: "Без него дашборд был бы пустым: именно он сохраняет, что сделал ИИ, за сколько и были ли ошибки.",
      does: [
        "Принимает отчёты от Gemini, Claude и ChatGPT и кладёт их в базу (для карточки «Что сделано и обновлено»)",
        "Перед стартом задачи предупреждает о прошлых сбоях (preflight), сверяет версии навыков (skills) и чистит старый архив (prune)"
      ],
      manual: "Нет — ИИ вызывают его автоматически в начале и конце каждой задачи."
    },
    {agent: "roles", name: "Роли · Skill Registry", initials: "RL", role: enabledProfiles + "/" + profilesCount + " ролей · " + skillsCount + " навыков", x: 430, y: 406, w: 220, h: 48, style: "slate",
      what: "Справочник ролей ИИ и контроль версий их инструкций (навыков).",
      why: "Чтобы понимать, кто за что отвечает, и видеть, как правка инструкции повлияла на качество работы.",
      does: [
        "Управляет включёнными ролями (" + enabledProfiles + " из " + profilesCount + ") и дополнительными инструкциями",
        "Автоматически сохраняет историю изменений всех " + skillsCount + " локальных навыков и показывает отличия (diff)"
      ],
      manual: "По желанию — здесь можно включать/выключать роли и смотреть историю правок инструкций."
    },
    {agent: "collector", name: "Mac Collector (TG)", initials: "TG", role: collectorState, x: 815, y: 406, w: 205, h: 48, style: "slate",
      what: "Фоновый сборщик сообщений из разрешённых рабочих чатов Telegram.",
      why: "Чтобы ИИ-секретарь и PM видели свежие поручения и решения из Telegram без ручного пересылания.",
      does: [
        "Читает только разрешённые чаты (" + collectorState + ") в локальную базу на Mac",
        latest ? ("Сейчас ошибок чтения: " + latest.read_errors + ", в очереди анализа: " + data.collector.pending) : "Сборщик сейчас не подключён"
      ],
      manual: "Нет — работает по расписанию в фоне; ручная проверка в разделе «Аудит → Сервис»."
    },

    // Row 6: Database, Audit & Remote/Push
    {agent: "efficiency", name: "Аудит · Cost · Health", initials: "EA", role: (healthScore != null ? ("Здоровье " + healthScore + "% · ") : "") + enabledEvalCount + "/" + evalCount + " проверок", x: 60, y: 504, w: 205, h: 48, style: "green",
      what: "Внутренний контролёр качества и советник по экономии денег.",
      why: "Автоматически проверяет каждую выполненную задачу и показывает, где ИИ тратит лишние деньги или ошибается.",
      does: [
        "Проверяет каждый прогон по " + enabledEvalCount + " из " + evalCount + " правил (ошибки, циклы, факт приёмки, лимит цены)",
        "Считает общий индекс здоровья системы (" + (healthScore != null ? (healthScore + "% · повторяющихся сбоев: " + recurringFailures) : "ожидает данные") + ")",
        "Советник по экономии: " + (costAdvisor && costAdvisor.saving_pct ? ("можно экономить -" + costAdvisor.saving_pct + "% (~$" + Number(costAdvisor.saving_usd || 0).toFixed(4) + ") на модели " + costAdvisor.economy_model) : "анализирует тарифы и подсказывает более выгодные модели")
      ],
      manual: "Нет — запускается сам после каждой сессии; рекомендации и правила в разделе «Аудит и настройки»."
    },
    {agent: "sqlite", name: "state.sqlite + FTS5", initials: "DB", role: sessions.length + " сессий · " + cmdCount + " команд", x: 410, y: 502, w: 260, h: 52, style: "router",
      what: "Единая локальная база данных J.A.R.V.I.S. на диске вашего Mac.",
      why: "Хранит всю историю работы без облаков и подписок, с мгновенным полнотекстовым поиском.",
      does: [
        "Хранит все " + sessions.length + " сессий, " + cmdCount + " системных команд, аудит, тарифы и настройки",
        "Хранит память сбоев, версии навыков и очередь удалённых команд с телефона"
      ],
      manual: "Нет — управляется автоматически; хранится в папке .jarvis-control/state.sqlite."
    },
    {agent: "handoff_push", name: "Remote · Handoff · Push", initials: "HP", role: notifOn ? "Телефон · Handoff · Push вкл" : "Телефон · Handoff · Push выкл", x: 815, y: 504, w: 205, h: 48, style: "green",
      what: "Мост для работы с телефона, передачи контекста между ИИ и уведомлений на Mac.",
      why: "Позволяет управлять компьютерами с телефона, бесшовно менять ИИ и сразу узнавать о сбоях.",
      does: [
        "Принимает команды с телефона по MCP Streamable HTTP через постоянный Tailscale Funnel (Air + Pro, для Gemini, Claude и ChatGPT) с защитой от удаления",
        "Кнопка «📋 В другой ИИ» собирает готовый бриф сессии и обновляет LATEST.md",
        "Уведомления macOS: " + (notifOn ? "включены (предупредят о сбое или важном завершении)" : "выключены (переключатель 🔔 в шапке)")
      ],
      manual: "По желанию — тумблер 🔔 и кнопка «В другой ИИ» в шапке; подтверждение опасных команд с Mac."
    },

    // Row 7: Memory & Boards
    {agent: "obsidian", name: "Obsidian-RAM", initials: "OB", role: "Оперативная память ИИ (на Mac)", x: 60, y: 608, w: 210, h: 50, style: "slate",
      what: "Быстрая оперативная память (RAM) в виде Markdown-заметок на Mac.",
      why: "Чтобы при переходе между Gemini, Claude и ChatGPT новый ИИ за секунду входил в курс дела.",
      does: [
        "Хранит краткие карточки активных проектов (№10, №15, №17, №18) и точку входа LATEST.md",
        "Поддерживает быстрый локальный гибридный поиск по всем заметкам"
      ],
      manual: "Нет — ИИ обновляют заметки сами; при желании можно открыть и почитать в Obsidian."
    },
    {agent: "gdrive", name: "Google Drive", initials: "GD", role: "Долгосрочная память SSD (Docs/Sheets)", x: 310, y: 608, w: 210, h: 50, style: "slate",
      what: "Главный архив и источник истины (SSD) в облаке Google.",
      why: "Официальные документы доступны вам с любого устройства и ими удобно делиться с командой.",
      does: [
        "Хранит Паспорта проектов, утверждённые ТЗ для разработчиков и мастер-Реестр проектов в Sheets",
        "Служит очередью команд для мобильного Gemini (через Google Таблицу)"
      ],
      manual: "Да — здесь вы читаете готовые ТЗ, паспорта и делитесь ими с коллегами."
    },
    {agent: "miro", name: "Miro", initials: "MR", role: "Визуальные доски и схемы", x: 560, y: 608, w: 210, h: 50, style: "slate",
      what: "Интерактивные доски для схем процессов и архитектуры проектов.",
      why: "Нагляднее текста при обсуждении процессов (например, внутренняя база знаний и сервис заявок) с командой.",
      does: [
        "ИИ умеет читать стикеры и схемы с ваших досок Miro и дорисовывать новые блоки через API"
      ],
      manual: "Да — для визуальных обсуждений и презентаций команде."
    },
    {agent: "trello", name: "Trello", initials: "TR", role: "Доски задач и статусы", x: 810, y: 608, w: 210, h: 50, style: "slate",
      what: "Канбан-доски с текущими задачами, дедлайнами и ответственными.",
      why: "Позволяет видеть реальный прогресс по этапам проектов на одной доске.",
      does: [
        "Синхронизирует статусы карточек и контрольные точки с реестром проектов"
      ],
      manual: "Да — ведение и контроль задач по проектам."
    },

    // Row 8: Execution Channels & Devices
    {agent: "freefall", name: "Jarvis Freefall", initials: "FF", role: "Управление мышкой и экраном", x: 140, y: 710, w: 210, h: 50, style: "green",
      what: "«Руки и глаза» ИИ — приложение для управления интерфейсом Mac/Windows.",
      why: "Нужен для программ, у которых нет API (нажать кнопку, прокрутить окно, проверить экран).",
      does: [
        "Работает в 3 режимах: Drive (реальная мышь/клавиатура), Background (фон) и Test (без кликов)",
        "Двойное нажатие Esc мгновенно останавливает любое действие"
      ],
      manual: "Только для запуска реальных кликов (режим Drive требует вашего подтверждения)."
    },
    {agent: "cdp", name: "Chrome CDP", initials: "CP", role: "Автоматизация браузера Chrome", x: 435, y: 710, w: 210, h: 50, style: "green",
      what: "Управляемый браузер Chrome с отдельным рабочим профилем (JARVIS-CDP).",
      why: "Позволяет ИИ открывать сайты, проверять веб-кабинеты и собирать данные, не мешая вашему основному Chrome.",
      does: [
        "Выполняет браузерные действия автоматически в изолированном окне",
        "Управляется напрямую из блока «Пульт и устройства»"
      ],
      manual: "Нет — запускается по команде из панели или от ИИ."
    },
    {agent: "devices", name: "Air · Pro · Win · Hetzner", initials: "DV", role: "Парк ваших компьютеров и серверов", x: 730, y: 710, w: 220, h: 50, style: "slate",
      what: "Все ваши устройства, на которых J.A.R.V.I.S. может выполнять задачи.",
      why: "Чтобы из одного чата (в том числе с телефона) можно было запустить работу на нужном компьютере.",
      does: [
        "MacBook Air (Jarvis Control Remote) и MacBook Pro (Jarvis Control Pro) подключены напрямую через Tailscale Funnel; Windows и Hetzner — по SSH",
        "Отслеживает онлайн-статус каждого узла и не даёт запускать команды на занятую сессию"
      ],
      manual: "Один раз прописать SSH-псевдонимы нужных устройств в devices.json."
    },

    // Row 9: Final Output
    {agent: "result", name: "Итог и отчёт в Control", initials: "OK", role: "Готовый проверенный результат", x: 405, y: 808, w: 270, h: 52, style: "green",
      what: "Финальная точка каждой задачи — прозрачный отчёт о результате.",
      why: "Вы за 10 секунд видите, что именно сделано, проверено ли это, сколько стоило и нет ли проблем.",
      does: [
        "Формирует карточку «Что сделано и обновлено» со списком файлов и фактом проверки",
        "Показывает оценку качества (Eval Score), советы по экономии и присылает уведомление при сбое"
      ],
      manual: "Да — здесь вы принимаете готовую работу."
    }
  ];

  const nodes = rawNodes.map(n => {
    const stat = activity.stats.get(n.agent) || null;
    const isActive = Boolean(stat);
    const isRunning = Boolean(stat?.running);
    return {
      ...n,
      active: isActive,
      running: isRunning,
      dimmed: hasAnyLive && !isActive,
      activityBadge: badgeFor(n.agent),
      recentEvents: stat?.events || [],
      recentCount: stat?.count || 0,
      lastTs: stat?.lastTs || 0
    };
  });

  const isEdgeActive = (src, dst) => {
    const s = activity.stats.get(src);
    const d = activity.stats.get(dst);
    return Boolean(s && d);
  };
  const isEdgeRunning = (src, dst) => {
    const s = activity.stats.get(src);
    const d = activity.stats.get(dst);
    return Boolean(s && d && (s.running || d.running));
  };

  const rawEdges = [
    {source: "owner", target: "claude", path: "M 540 76 L 540 96 L 245 96 L 245 118", message: "Задачи для Claude"},
    {source: "owner", target: "chatgpt", path: "M 540 76 L 540 118", message: "Задачи для ChatGPT"},
    {source: "owner", target: "gemini", path: "M 540 76 L 540 96 L 835 96 L 835 118", message: "Задачи для Gemini"},

    {source: "claude", target: "control", path: "M 245 166 L 245 188 L 540 188 L 540 212", message: "Сессии и отчёты Claude"},
    {source: "chatgpt", target: "control", path: "M 540 166 L 540 212", message: "Сессии и отчёты ChatGPT"},
    {source: "gemini", target: "control", path: "M 835 166 L 835 188 L 540 188 L 540 212", message: "Отчёты и действия Gemini"},

    {source: "control", target: "server", path: "M 540 264 L 540 308", message: "Передача запросов в ядро"},

    {source: "server", target: "ui", path: "M 405 334 L 265 334", message: "Данные на экран дашборда"},
    {source: "server", target: "observer", path: "M 675 334 L 815 334", message: "Запрос контекста и поиска"},
    {source: "server", target: "roles", path: "M 540 360 L 540 406", message: "Проверка ролей и версий навыков"},

    {source: "ui", target: "telemetry", path: "M 162 358 L 162 406", message: "Регистрация событий и проверок"},
    {source: "telemetry", target: "sqlite", path: "M 265 430 L 340 430 L 340 528 L 410 528", message: "Сохранение отчёта и расчёт цены"},
    {source: "telemetry", target: "efficiency", path: "M 162 454 L 162 504", message: "Передача прогона на аудит качества"},
    {source: "efficiency", target: "result", path: "M 162 552 L 162 834 L 405 834", message: "Оценка качества, здоровье и экономия"},

    {source: "roles", target: "sqlite", path: "M 540 454 L 540 502", message: "Сохранение ролей и версий навыков"},
    {source: "observer", target: "collector", path: "M 918 358 L 918 406", message: "Сверка чатов и контекста"},
    {source: "collector", target: "sqlite", path: "M 815 430 L 740 430 L 740 528 L 670 528", message: "Статус сборов Telegram"},
    {source: "sqlite", target: "handoff_push", path: "M 670 540 L 815 540", message: "Удалённые задачи, Handoff и Push"},
    {source: "handoff_push", target: "obsidian", path: "M 918 552 L 918 566 L 210 566 L 210 608", message: "Автообновление LATEST.md"},
    {source: "handoff_push", target: "result", path: "M 1020 528 L 1046 528 L 1046 834 L 675 834", message: "Уведомления на Mac и итог с телефона"},

    {source: "sqlite", target: "obsidian", path: "M 540 554 L 540 580 L 165 580 L 165 608", message: "Горячий контекст RAM"},
    {source: "sqlite", target: "gdrive", path: "M 540 554 L 540 580 L 415 580 L 415 608", message: "Паспорта и ТЗ (SSD)"},
    {source: "sqlite", target: "miro", path: "M 540 554 L 540 580 L 665 580 L 665 608", message: "Визуальные схемы"},
    {source: "sqlite", target: "trello", path: "M 540 554 L 540 580 L 915 580 L 915 608", message: "Статусы и задачи"},

    {source: "obsidian", target: "freefall", path: "M 165 658 L 165 684 L 245 684 L 245 710", message: "Контекст для действий на экране"},
    {source: "gdrive", target: "cdp", path: "M 415 658 L 415 684 L 540 684 L 540 710", message: "Данные для браузера"},
    {source: "miro", target: "cdp", path: "M 665 658 L 665 684 L 540 684 L 540 710", message: "Доски в браузере"},
    {source: "trello", target: "devices", path: "M 915 658 L 915 684 L 840 684 L 840 710", message: "Задачи на компьютеры"},

    {source: "freefall", target: "result", path: "M 245 760 L 245 784 L 540 784 L 540 808", message: "Результат действий на экране"},
    {source: "cdp", target: "result", path: "M 540 760 L 540 808", message: "Результат работы в Chrome"},
    {source: "devices", target: "result", path: "M 840 760 L 840 784 L 540 784 L 540 808", message: "Итоги выполнения на устройствах"}
  ];

  const edges = rawEdges.map(e => ({
    ...e,
    live: isEdgeActive(e.source, e.target),
    running: isEdgeRunning(e.source, e.target)
  }));

  const tiers = [
    {y: 22, label: "ВХОД"},
    {y: 112, label: "ИИ"},
    {y: 206, label: "ЦЕНТР"},
    {y: 304, label: "ЯДРО"},
    {y: 500, label: "БАЗА"},
    {y: 602, label: "ПАМЯТЬ"},
    {y: 704, label: "ИСПОЛН."}
  ];

  return {nodes, edges, tiers, run: null, activity};
}

function graphData() {
  if (graphSelection === "system") return systemArchitectureGraph();
  const run = activeRunForGraph();
  const handoffs = run?.events.filter(event => event.kind === "handoff") || [];
  const roles = new Set(run?.events.flatMap(event => [event.agent, event.target]).filter(Boolean) || []);
  const nodes = [];
  for (const role of roles) {
    const i = nodes.length;
    nodes.push({agent: role, x: 38 + i % 4 * 244, y: 58 + Math.floor(i / 4) * 185, task: ""});
  }
  const toolsByAgent = collectNodeTools(run);
  for (const node of nodes) {
    node.tools = [...(toolsByAgent.get(node.agent)?.values() || [])];
  }
  const edges = [];
  for (const event of handoffs) {
    let edge = edges.find(e => e.source === event.agent && e.target === event.target);
    if (!edge) {
      edge = {source: event.agent, target: event.target, handoffs: []};
      edges.push(edge);
    }
    edge.actual = true;
    edge.message = event.message;
    edge.handoffs.push(event);
    edge.live = run.status === "running" && (run.active.some(([kind, agent]) => kind === "agent" && agent === event.target)
      || Date.now() - Date.parse(event.time) < 15000);
  }
  return {nodes, edges, run};
}

function renderInspector(nodes, run, edges = []) {
  const stage = find("#workflow-stage");
  const panel = find("#node-inspector");
  if (!stage || !panel) return;
  if (!inspectedRole || !nodes.some(n => n.agent === inspectedRole)) {
    panel.hidden = true;
    stage.classList.remove("inspecting");
    return;
  }
  const node = nodes.find(n => n.agent === inspectedRole);
  const toolsWrap = find("#inspector-tools-wrap");
  const evTitle = find("#inspector-events-title");

  if (graphSelection === "system") {
    panel.hidden = false;
    stage.classList.add("inspecting");
    find("#inspector-initials").textContent = node.initials || "SY";
    find("#inspector-name").textContent = node.name || node.agent;
    find("#inspector-role").textContent = node.role || "Модуль J.A.R.V.I.S.";
    find("#inspector-audit").hidden = true;
    find("#inspector-profile").hidden = true;
    if (toolsWrap) toolsWrap.hidden = true;
    if (evTitle) evTitle.textContent = "ПАСПОРТ МОДУЛЯ";

    const incoming = edges.filter(e => e.target === node.agent);
    const outgoing = edges.filter(e => e.source === node.agent);
    const stats = find("#inspector-stats");
    stats.replaceChildren();
    for (const [label, value] of [
      ["Статус", node.running ? "В работе" : node.active ? ("Активен (" + agoLabel(node.lastTs) + ")") : "Ожидание"],
      ["За " + windowLabel(liveWindowMin), String(node.recentCount || 0) + " соб."],
      ["Связей", String(incoming.length + outgoing.length)]
    ]) {
      const box = element("div", "inspector-stat");
      box.append(element("span", "muted", label), element("strong", "", value));
      stats.append(box);
    }

    const eventsBox = find("#inspector-events");
    eventsBox.replaceChildren();
    const addCard = (title, bodyLines) => {
      const card = element("article", "inspector-event");
      const head = element("div", "inspector-event-head");
      head.append(element("strong", "", title));
      card.append(head);
      for (const line of bodyLines) card.append(element("p", "", line));
      eventsBox.append(card);
    };
    if (node.recentEvents?.length) {
      addCard(
        "Активность за последние " + windowLabel(liveWindowMin),
        node.recentEvents.slice(0, 8).map(ev => {
          const who = ev.agent ? (" [" + ev.agent.toUpperCase() + "]") : "";
          return time(ev.time) + " · " + ev.source + who + ": " + ev.message;
        })
      );
    }
    if (node.what) addCard("Что это", [node.what]);
    if (node.why) addCard("Зачем нужен", [node.why]);
    if (node.does?.length) addCard("Что делает", node.does.map(item => "• " + item));
    if (node.manual) addCard("Нужно ли трогать вручную", [node.manual]);
    if (incoming.length || outgoing.length) {
      const links = [
        ...incoming.map(e => "← От «" + (nodes.find(n => n.agent === e.source)?.name || e.source) + "»: " + e.message),
        ...outgoing.map(e => "→ В «" + (nodes.find(n => n.agent === e.target)?.name || e.target) + "»: " + e.message)
      ];
      addCard("Как связан с другими модулями", links);
    }
    return;
  }

  const profile = data.profiles.find(p => p.id === inspectedRole);
  if (!profile) {
    panel.hidden = true;
    stage.classList.remove("inspecting");
    return;
  }
  panel.hidden = false;
  stage.classList.add("inspecting");
  find("#inspector-initials").textContent = profile.initials;
  find("#inspector-name").textContent = profile.name;
  find("#inspector-role").textContent = profile.role;
  find("#inspector-profile").hidden = false;
  find("#inspector-audit").hidden = !(inspectedRole === "optimizer" && run?.review);
  if (toolsWrap) toolsWrap.hidden = false;
  if (evTitle) evTitle.textContent = "СОБЫТИЯ И ПЕРЕДАЧИ";

  const agentEvents = (run?.events || []).filter(e => e.agent === inspectedRole || e.target === inspectedRole);
  const handoffsOut = agentEvents.filter(e => e.kind === "handoff" && e.agent === inspectedRole).length;
  const handoffsIn = agentEvents.filter(e => e.kind === "handoff" && e.target === inspectedRole).length;
  const toolCalls = agentEvents.filter(e => e.agent === inspectedRole && /^(skill|plugin)_started$/.test(e.kind)).length;
  const failures = agentEvents.filter(e => e.agent === inspectedRole && e.kind.endsWith("_failed")).length;

  const stats = find("#inspector-stats");
  stats.replaceChildren();
  for (const [label, value] of [
    ["Инструменты", String(toolCalls)],
    ["Вх / Исх", handoffsIn + " / " + handoffsOut],
    ["Ошибки", String(failures)]
  ]) {
    const box = element("div", "inspector-stat");
    box.append(element("span", "muted", label), element("strong", "", value));
    stats.append(box);
  }

  const toolsBox = find("#inspector-tools");
  toolsBox.replaceChildren();
  if (node.tools?.length) {
    for (const tool of node.tools) {
      const icon = tool.kind === "plugin" ? "◇ " : "✦ ";
      const suffix = tool.count > 1 ? " ×" + tool.count : "";
      toolsBox.append(element("span", "tool-pill " + tool.kind + " " + tool.state, icon + tool.label + suffix));
    }
  } else {
    toolsBox.append(element("p", "muted", "Вызовов инструментов в этом прогоне нет."));
  }

  const eventsBox = find("#inspector-events");
  eventsBox.replaceChildren();
  if (agentEvents.length) {
    for (const ev of [...agentEvents].reverse()) {
      const item = element("article", "inspector-event");
      const head = element("div", "inspector-event-head");
      const label = eventLabels[ev.kind] || ev.kind;
      const dir = ev.kind === "handoff" ? (" · " + actor(ev.agent) + " → " + actor(ev.target)) : "";
      head.append(element("strong", "", label + dir), element("time", "", time(ev.time)));
      item.append(head, element("p", "", ev.message));
      if (ev.kind === "handoff") {
        const btn = element("button", "secondary event-action", ev.payload ? "✉ Текст передачи" : "Детали передачи");
        btn.type = "button";
        btn.addEventListener("click", () => openHandoffModal([ev], run, actor(ev.agent) + " → " + actor(ev.target)));
        item.append(btn);
      }
      eventsBox.append(item);
    }
  } else {
    eventsBox.append(element("p", "muted", "Событий по этому агенту в выбранном прогоне нет."));
  }
}

function syncModeButtons() {
  const isFlame = viewMode === "flame";
  const isSystem = !isFlame && graphSelection === "system";
  const isRunGraph = !isFlame && graphSelection !== "system";
  find("#view-mode-system")?.setAttribute("aria-pressed", String(isSystem));
  find("#view-mode-graph")?.setAttribute("aria-pressed", String(isRunGraph));
  find("#view-mode-flame")?.setAttribute("aria-pressed", String(isFlame));
  const zc = find("#zoom-controls");
  if (zc) zc.hidden = isFlame;
  const picker = find("#live-window-picker");
  if (picker) picker.hidden = !isSystem;
  const sum = find("#workflow-live-summary");
  if (sum) sum.hidden = !isSystem;
  document.querySelectorAll("#live-window-picker [data-window]").forEach(btn => {
    btn.setAttribute("aria-pressed", String(Number(btn.dataset.window) === liveWindowMin));
  });
}

function renderWorkflow() {
  if (!data) return;
  const view = find("#workflow-view");
  const availableIds = new Set(["system", ...data.runs.map(r => r.id)]);
  if (!availableIds.has(graphSelection)) graphSelection = "system";
  if (view && document.activeElement !== view) {
    fillRunSelect(view, data.runs, {includeSystem: true, preferred: graphSelection});
  }
  syncModeButtons();

  const isSystem = graphSelection === "system";
  const {nodes, edges, tiers = [], run, activity = null} = graphData();
  const titleEl = find("#workflow-title");
  const ctxEl = find("#workflow-context");
  const sumEl = find("#workflow-live-summary");

  if (titleEl) {
    titleEl.textContent = viewMode === "flame"
      ? ("Flamegraph · " + (run?.title || "Сессия"))
      : isSystem
        ? "Общая архитектура J.A.R.V.I.S."
        : (run?.title || "Граф сессии");
  }
  if (ctxEl) {
    ctxEl.textContent = viewMode === "flame"
      ? "Распределение времени и стоимости по шагам выбранной сессии"
      : isSystem
        ? ("Живая подсветка за последние " + windowLabel(liveWindowMin) + " · клик по модулю открывает паспорт и события")
        : (run ? (run.source + " · " + statuses[run.status] + " · клик по узлу открывает детали, по ✉ — текст передачи") : "Выберите сессию в списке ниже");
  }
  if (sumEl && isSystem && activity) {
    if (activity.totalEvents > 0) {
      sumEl.classList.remove("idle");
      const execs = activity.activeExecutors.length ? (" · " + activity.activeExecutors.join(", ")) : "";
      const roles = activity.activeRoles.length ? (" · " + activity.activeRoles.length + " рол.") : "";
      sumEl.textContent = "● " + windowLabel(liveWindowMin) + ": " + activity.totalEvents + " соб." + execs + roles;
    } else {
      sumEl.classList.add("idle");
      sumEl.textContent = "Тихо за " + windowLabel(liveWindowMin);
    }
  }

  drawGraph(nodes, edges, run, tiers);
  renderInspector(nodes, run, edges);
  renderFlamegraph();
  if (!didInitialFit && isSystem && viewMode === "graph") {
    didInitialFit = true;
    requestAnimationFrame(() => fitGraph());
  }
}

function drawGraph(nodes, edges, run, tiers = []) {
  const board = find("#workflow-board");
  const nodeLayer = find("#workflow-nodes");
  if (!board || !nodeLayer) return;
  nodeLayer.replaceChildren();
  const heights = new Map();
  const isSystem = graphSelection === "system";

  for (const node of nodes) {
    const profile = isSystem
      ? {initials: node.initials, name: node.name, role: node.role, enabled: true}
      : data.profiles.find(p => p.id === node.agent);
    if (!profile) continue;
    const latest = run?.events.filter(e => e.agent === node.agent && e.kind.startsWith("agent_")).at(-1);
    const active = isSystem ? Boolean(node.active) : run?.active.some(([kind, id]) => kind === "agent" && id === node.agent);
    const isRunning = isSystem && Boolean(node.running);
    const isDimmed = isSystem && Boolean(node.dimmed);
    const status = isSystem
      ? (node.state || "Готов")
      : (node.agent === "optimizer" && run?.review ? "Отчёт готов" : active ? "В работе" : latest?.kind === "agent_failed" ? "Ошибка" : latest?.kind === "agent_finished" ? "Завершено" : profile.enabled ? "Готов" : "Выключен");

    const card = element("button", isSystem
      ? ("graph-node fc-node fc-" + (node.style || "slate")
          + (isRunning ? " is-running" : active ? " live-glow" : "")
          + (isDimmed ? " is-dimmed" : "")
          + (inspectedRole === node.agent ? " selected" : ""))
      : ("graph-node" + (active ? " active" : "") + (inspectedRole === node.agent ? " selected" : "")));
    card.type = "button";
    card.style.left = node.x + "px";
    card.style.top = node.y + "px";
    if (isSystem && node.w) card.style.width = node.w + "px";
    if (isSystem && node.h) card.style.height = node.h + "px";
    card.dataset.agent = node.agent;

    if (isSystem) {
      card.append(element("strong", "", profile.name));
      if (node.activityBadge) {
        card.append(element("span", "fc-activity", node.activityBadge));
        card.title = profile.name + " · " + node.activityBadge;
      }
    } else {
      const title = element("div", "graph-node-title");
      title.append(element("span", "initials", profile.initials), element("strong", "", profile.name));
      const task = node.task || latest?.message || profile.role;
      card.append(title, element("span", "graph-task", task));
      if (node.tools?.length) {
        const toolBar = element("div", "graph-tools");
        for (const tool of node.tools) {
          const icon = tool.kind === "plugin" ? "◇ " : "✦ ";
          const suffix = tool.count > 1 ? " ×" + tool.count : "";
          const pill = element("span", "tool-pill " + tool.kind + " " + tool.state, icon + tool.label + suffix);
          pill.title = (tool.kind === "plugin" ? "Плагин: " : "Навык: ") + tool.label;
          toolBar.append(pill);
        }
        card.append(toolBar);
      }
      card.append(element("span", "graph-state", status));
    }
    card.addEventListener("click", () => {
      inspectedRole = inspectedRole === node.agent ? null : node.agent;
      renderWorkflow();
    });
    nodeLayer.append(card);
    heights.set(node.agent, card.offsetHeight || defaultNodeHeight);
  }

  const width = Math.max(isSystem ? 1080 : 980, ...nodes.map(node => node.x + (node.w || nodeWidth) + 50));
  const height = Math.max(isSystem ? 895 : 320, ...nodes.map(node => node.y + (node.h || heights.get(node.agent) || defaultNodeHeight) + 40));
  boardSize = {width, height};
  board.style.width = width + "px";
  board.style.height = height + "px";
  applyZoom(graphZoom);

  const layer = find("#workflow-edges");
  layer.setAttribute("viewBox", "0 0 " + width + " " + height);
  layer.setAttribute("preserveAspectRatio", "xMinYMin meet");
  const markers = svg("defs", {});
  for (const [id, color] of [["plan-arrow", "#64748d"], ["actual-arrow", "#7ce6bf"], ["live-arrow", "#b4abff"]]) {
    const marker = svg("marker", {id, markerWidth: 7, markerHeight: 7, refX: 6, refY: 3.5, orient: "auto"});
    marker.append(svg("path", {d: "M 0 0 L 7 3.5 L 0 7 Z", fill: color}));
    markers.append(marker);
  }
  layer.replaceChildren(markers);
  if (isSystem && tiers.length) {
    for (const tier of tiers) {
      const label = svg("text", {x: 12, y: tier.y + 28, class: "fc-tier-label"});
      label.textContent = tier.label;
      layer.append(label);
    }
  }

  edges.forEach((edge) => {
    const a = nodes.find(node => node.agent === edge.source);
    const b = nodes.find(node => node.agent === edge.target);
    if (!a || !b) return;
    const hA = heights.get(a.agent) || defaultNodeHeight;
    const hB = heights.get(b.agent) || defaultNodeHeight;
    let x1, y1, x2, y2, shape;
    if (isSystem && edge.path) {
      shape = edge.path;
      x1 = a.x + (a.w || nodeWidth) / 2; y1 = a.y + (a.h || hA);
      x2 = b.x + (b.w || nodeWidth) / 2; y2 = b.y;
    } else {
      const right = b.x >= a.x;
      x1 = right ? a.x + nodeWidth : a.x; x2 = right ? b.x : b.x + nodeWidth;
      y1 = a.y + hA / 2; y2 = b.y + hB / 2;
      const bend = Math.max(55, Math.abs(x2 - x1) * 0.45) * (right ? 1 : -1);
      shape = "M " + x1 + " " + y1 + " C " + (x1 + bend) + " " + y1 + " " + (x2 - bend) + " " + y2 + " " + x2 + " " + y2;
    }
    const live = Boolean(edge.live);
    const running = Boolean(edge.running);
    const pathClass = isSystem
      ? ("fc-edge" + (running ? " running" : live ? " live" : ""))
      : ("workflow-edge " + (live ? "live" : edge.actual ? "actual" : "planned"));
    const markerId = isSystem
      ? (running ? "live-arrow" : live ? "actual-arrow" : "plan-arrow")
      : (live ? "live-arrow" : edge.actual ? "actual-arrow" : "plan-arrow");
    const path = svg("path", {d: shape, class: pathClass, "marker-end": "url(#" + markerId + ")"});
    const title = svg("title", {});
    title.textContent = edge.message || actor(edge.source) + " → " + actor(edge.target);
    path.append(title);
    layer.append(path);
    if (live || running) layer.append(svg("path", {d: shape, class: "workflow-pulse"}));

    if (edge.actual && edge.handoffs?.length) {
      const openEdge = () => openHandoffModal(edge.handoffs, run, actor(edge.source) + " → " + actor(edge.target));
      const hit = svg("path", {d: shape, class: "workflow-edge-hit"});
      const hitTitle = svg("title", {});
      hitTitle.textContent = "Открыть текст передачи: " + actor(edge.source) + " → " + actor(edge.target);
      hit.append(hitTitle);
      hit.addEventListener("click", openEdge);
      layer.append(hit);

      const hasPayload = edge.handoffs.some(item => item.payload);
      const badgeLabel = edge.handoffs.length > 1 ? "✉ " + edge.handoffs.length : "✉";
      const edgeBtn = element("button", "edge-badge" + (hasPayload ? " has-payload" : ""), badgeLabel);
      edgeBtn.type = "button";
      edgeBtn.style.left = ((x1 + x2) / 2) + "px";
      edgeBtn.style.top = ((y1 + y2) / 2) + "px";
      edgeBtn.title = (hasPayload ? "Показать текст передачи: " : "Детали передачи: ") + (edge.message || "");
      edgeBtn.setAttribute("aria-label", "Текст передачи " + actor(edge.source) + " → " + actor(edge.target));
      edgeBtn.addEventListener("click", openEdge);
      nodeLayer.append(edgeBtn);
    }
  });
}

function renderFlamegraph() {
  const panel = find("#flame-panel");
  const stage = find("#workflow-stage");
  if (!panel || !stage) return;
  const isFlame = viewMode === "flame";
  panel.hidden = !isFlame;
  stage.hidden = isFlame;
  if (!isFlame) return;
  const run = activeRunForGraph();
  const bars = find("#flame-bars");
  const waste = find("#flame-waste");
  const summary = find("#flame-summary");
  bars.replaceChildren();
  waste.replaceChildren();
  if (!run || !run.review?.spans?.length) {
    summary.textContent = "Нет данных о длительности шагов в выбранной сессии.";
    bars.append(element("p", "muted", "Выберите завершённую сессию с событиями agent/plugin/skill."));
    return;
  }
  const spans = run.review.spans;
  const isCost = flameMetric === "cost";
  const maxVal = Math.max(...spans.map(s => isCost ? (s.est_cost_usd || 0) : (s.self_s || 0)), 0.0001);
  summary.textContent = run.source + " · " + run.title + " · " + spans.length + " шагов · " + (isCost ? "стоимость ($)" : "время (с)");
  for (const sp of spans) {
    const val = isCost ? (sp.est_cost_usd || 0) : (sp.self_s || 0);
    const pct = Math.max(2, Math.min(100, Math.round((val / maxVal) * 100)));
    const row = element("div", "flame-row");
    const label = element("div", "flame-label");
    label.append(element("strong", "", sp.label), element("small", "muted", sp.category + " · " + sp.agent));
    const track = element("div", "flame-track");
    const fill = element("div", "flame-fill " + sp.category + (sp.status === "failed" ? " failed" : ""));
    fill.style.width = pct + "%";
    track.append(fill);
    const metricText = isCost
      ? (sp.est_cost_usd == null ? "—" : "$" + sp.est_cost_usd.toFixed(6))
      : (sp.self_s.toFixed(2) + " с (" + sp.share_pct + "%)");
    row.append(label, track, element("span", "flame-value", metricText));
    bars.append(row);
  }
  const wasteItems = run.review.waste || [];
  if (wasteItems.length) {
    waste.append(element("h3", "", "Отчёт по перерасходу (Waste Report)"));
    for (const item of wasteItems) {
      waste.append(element("span", "observed-chip", item.kind + ": " + item.label + (item.count > 1 ? " ×" + item.count : "")));
    }
  } else {
    waste.append(element("span", "muted", "Явных потерь (повторных вызовов или циклов) не обнаружено."));
  }
}

document.querySelectorAll("#live-window-picker [data-window]").forEach(btn => {
  btn.addEventListener("click", () => {
    liveWindowMin = Number(btn.dataset.window) || 15;
    renderWorkflow();
  });
});

find("#workflow-zoom-in")?.addEventListener("click", () => applyZoom(graphZoom + 0.15));
find("#workflow-zoom-out")?.addEventListener("click", () => applyZoom(graphZoom - 0.15));
find("#workflow-zoom-reset")?.addEventListener("click", () => applyZoom(1));
find("#workflow-zoom-fit")?.addEventListener("click", fitGraph);

const workflowScroll = find("#workflow-scroll");
if (workflowScroll) {
  workflowScroll.addEventListener("wheel", event => {
    if (!event.ctrlKey && !event.metaKey) return;
    event.preventDefault();
    applyZoom(graphZoom + (event.deltaY < 0 ? 0.1 : -0.1));
  }, {passive: false});
  workflowScroll.addEventListener("pointerdown", event => {
    if (event.button !== 0 || event.target.closest(".graph-node, .edge-badge, .workflow-edge-hit")) return;
    panState = {x: event.clientX, y: event.clientY, left: workflowScroll.scrollLeft, top: workflowScroll.scrollTop};
    workflowScroll.classList.add("panning");
    workflowScroll.setPointerCapture(event.pointerId);
  });
  workflowScroll.addEventListener("pointermove", event => {
    if (!panState) return;
    workflowScroll.scrollLeft = panState.left - (event.clientX - panState.x);
    workflowScroll.scrollTop = panState.top - (event.clientY - panState.y);
  });
  const stopPan = () => {
    if (!panState) return;
    panState = undefined;
    workflowScroll.classList.remove("panning");
  };
  workflowScroll.addEventListener("pointerup", stopPan);
  workflowScroll.addEventListener("pointercancel", stopPan);
}

find("#inspector-close")?.addEventListener("click", () => { inspectedRole = null; renderWorkflow(); });
find("#inspector-profile")?.addEventListener("click", () => { if (inspectedRole) openProfile(inspectedRole); });
find("#inspector-audit")?.addEventListener("click", () => { const run = activeRunForGraph(); if (run?.review) openEfficiency(run); });

find("#workflow-view")?.addEventListener("change", event => {
  graphSelection = event.target.value;
  inspectedRole = null;
  if (graphSelection === "system") viewMode = "graph";
  renderWorkflow();
  if (graphSelection === "system") requestAnimationFrame(() => fitGraph());
});

find("#workflow-show-commands")?.addEventListener("click", () => {
  showCommandRuns = !showCommandRuns;
  renderWorkflow();
  if (typeof renderRuns === "function") renderRuns();
  if (typeof renderEfficiency === "function") renderEfficiency();
});

find("#view-mode-system")?.addEventListener("click", () => {
  viewMode = "graph";
  graphSelection = "system";
  inspectedRole = null;
  renderWorkflow();
  requestAnimationFrame(() => fitGraph());
});

find("#view-mode-graph")?.addEventListener("click", () => {
  viewMode = "graph";
  if (graphSelection === "system") {
    const r = latestSessionRun();
    if (r) graphSelection = r.id;
  }
  inspectedRole = null;
  renderWorkflow();
});

find("#view-mode-flame")?.addEventListener("click", () => {
  viewMode = "flame";
  if (graphSelection === "system") {
    const r = latestSessionRun();
    if (r) graphSelection = r.id;
  }
  renderWorkflow();
});

find("#flame-mode-time")?.addEventListener("click", () => {
  flameMetric = "time";
  find("#flame-mode-time").setAttribute("aria-pressed", "true");
  find("#flame-mode-cost").setAttribute("aria-pressed", "false");
  renderFlamegraph();
});

find("#flame-mode-cost")?.addEventListener("click", () => {
  flameMetric = "cost";
  find("#flame-mode-time").setAttribute("aria-pressed", "false");
  find("#flame-mode-cost").setAttribute("aria-pressed", "true");
  renderFlamegraph();
});
