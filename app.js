"use strict";

const find = (selector) => document.querySelector(selector);
const element = (tag, className, value) => {
  const item = document.createElement(tag);
  if (className) item.className = className;
  if (value != null) item.textContent = value;
  return item;
};
const dateFormat = new Intl.DateTimeFormat("ru", {
  timeZone: "Europe/Kyiv", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", second: "2-digit"
});
const numberFormat = new Intl.NumberFormat("ru");
const time = (stamp) => stamp ? dateFormat.format(new Date(stamp)) : "—";
const number = (value) => value == null ? "—" : numberFormat.format(value);
const usd = (value) => value == null ? "Нет данных" : "$" + Number(value).toFixed(value < 0.01 && value > 0 ? 6 : 4);
const statuses = {running: "В работе", done: "Завершено", failed: "Требует внимания"};
const eventLabels = {
  run_started: "Запуск", run_finished: "Итог", run_failed: "Ошибка запуска", handoff: "Передача задачи",
  agent_started: "Начало работы", agent_finished: "Результат", agent_failed: "Ошибка агента",
  plugin_started: "Вызов плагина", plugin_finished: "Ответ плагина", plugin_failed: "Ошибка плагина",
  skill_started: "Запуск навыка", skill_finished: "Результат навыка", skill_failed: "Ошибка навыка"
};
let data;
let selectedRun;
let filter = "observed";
let currentProfile;
let selectedReview;
let stateRequest = 0;
let latestApplied = 0;
let showCommandRuns = false;

function runSessionType(run) {
  if (run?.session_type) return run.session_type;
  const rid = String(run?.id || "");
  const src = String(run?.source || "");
  if (src === "Mac Collector" || rid.startsWith("collector-")) return "collector";
  if (src === "Chrome CDP" || src === "Freefall" || /^(cdp|ff)-[0-9a-f]{32}$/.test(rid)) return "command";
  return "session";
}

function runOptionLabel(run) {
  return "[" + run.source + "] " + run.title + " · " + time(run.ended || run.started);
}

function fillRunSelect(select, runs, {includeSystem = false, preferred = ""} = {}) {
  if (!select) return;
  const sessions = runs.filter((r) => runSessionType(r) === "session");
  const commands = runs.filter((r) => runSessionType(r) === "command");
  const collectors = runs.filter((r) => runSessionType(r) === "collector");
  const cmdCount = commands.length + collectors.length;
  const toggleBtn = find("#workflow-show-commands");
  if (toggleBtn) {
    toggleBtn.textContent = showCommandRuns ? "Только сессии" : ("Команды (" + cmdCount + ")");
    toggleBtn.setAttribute("aria-pressed", String(showCommandRuns));
    toggleBtn.hidden = cmdCount === 0;
  }
  const nodes = [];
  if (includeSystem) {
    const sysOpt = element("option", "", "Общая схема · модули и настройки");
    sysOpt.value = "system";
    nodes.push(sysOpt);
  }
  const makeOption = (run) => {
    const opt = element("option", "", runOptionLabel(run));
    opt.value = run.id;
    return opt;
  };
  if (!showCommandRuns) {
    nodes.push(...sessions.map(makeOption));
    const pinned = preferred && preferred !== "system" && !sessions.some((r) => r.id === preferred)
      ? runs.find((r) => r.id === preferred)
      : null;
    if (pinned) {
      const grp = element("optgroup");
      grp.label = "Выбранная команда";
      grp.append(makeOption(pinned));
      nodes.push(grp);
    }
  } else {
    if (sessions.length) {
      const grp = element("optgroup");
      grp.label = "Сессии (" + sessions.length + ")";
      grp.append(...sessions.map(makeOption));
      nodes.push(grp);
    }
    const bySource = new Map();
    for (const cmd of commands) {
      const key = cmd.source || "Команды";
      const list = bySource.get(key) || [];
      list.push(cmd);
      bySource.set(key, list);
    }
    for (const [src, list] of bySource.entries()) {
      const grp = element("optgroup");
      grp.label = "Команды: " + src + " (" + list.length + ")";
      grp.append(...list.map(makeOption));
      nodes.push(grp);
    }
    if (collectors.length) {
      const grp = element("optgroup");
      grp.label = "Фоновые: Mac Collector (" + collectors.length + ")";
      grp.append(...collectors.map(makeOption));
      nodes.push(grp);
    }
  }
  select.replaceChildren(...nodes);
  if (preferred && [...select.options].some((o) => o.value === preferred)) select.value = preferred;
}

function badge(status, label = statuses[status]) {
  return element("span", "status " + status, label);
}

async function api(path, payload) {
  const response = await fetch(path, {
    cache: "no-store",
    ...(payload === undefined ? {} : {
      method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(payload)
    })
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || "Сбой подключения");
  return result;
}

function actor(id) {
  return data?.profiles?.find((profile) => profile.id === id)?.name || id;
}

function renderRuns() {
  const picker = find("#run-select");
  const head = find("#run-head");
  const route = find("#route");
  const timeline = find("#timeline");
  if (!picker || !head || !timeline) return;
  const run = data.runs.find((item) => item.id === selectedRun);
  if (document.activeElement !== picker || !run || picker.value !== selectedRun) {
    fillRunSelect(picker, data.runs, {preferred: selectedRun});
  }
  picker.disabled = !run;
  if (route) {
    route.replaceChildren();
    route.hidden = true;
  }
  if (!run) {
    head.replaceChildren(element("p", "muted", "Завершённых сессий пока нет."));
    timeline.replaceChildren();
    return;
  }
  const runTitle = element("div");
  runTitle.append(element("h3", "", run.title), element("small", "", run.source + " · " + time(run.started)));
  head.replaceChildren(runTitle, badge(run.status));
  if (run.review?.evals) {
    const score = run.review.evals.score;
    head.append(badge(score === 100 ? "done" : score >= 75 ? "running" : "failed", "Eval " + score + "%"));
  }
  if (run.review) {
    const reviewButton = element("button", "secondary", "Оценка прогона");
    reviewButton.type = "button";
    reviewButton.addEventListener("click", () => openEfficiency(run));
    head.append(reviewButton);
  }
  const handoffs = run.events.filter((event) => event.kind === "handoff");
  const paths = [];
  for (const event of handoffs) {
    const last = paths.at(-1);
    if (last?.at(-1) === event.agent) last.push(event.target);
    else paths.push([event.agent, event.target]);
  }
  if (paths.length === 0) {
    for (const event of run.events) {
      if (event.kind === "agent_started" && !paths.some(([id]) => id === event.agent)) paths.push([event.agent]);
    }
  }
  if (route) {
    for (const path of paths) {
      const group = element("div", "route-group");
      for (const [index, id] of path.entries()) {
        if (index) group.append(element("span", "route-arrow", "→"));
        const chip = element("button", "route-chip", actor(id));
        chip.type = "button";
        if (run.active.some(([kind, agent]) => kind === "agent" && agent === id)) chip.classList.add("active");
        chip.addEventListener("click", () => openProfile(id));
        group.append(chip);
      }
      route.append(group);
    }
    route.hidden = paths.length === 0;
  }
  const changelog = find("#session-changelog");
  if (changelog) {
    const finishEvent = [...run.events].reverse().find((e) => e.kind === "run_finished" || e.kind === "run_failed");
    const agentOutcomes = run.events.filter((e) => (e.kind === "agent_finished" || e.kind === "agent_failed") && e.agent !== "optimizer");
    const hasPayload = Boolean(finishEvent?.payload);
    if (finishEvent || agentOutcomes.length) {
      changelog.hidden = false;
      const headRow = element("div", "session-changelog-head");
      headRow.append(element("span", "eyebrow", "ЧТО СДЕЛАНО И ОБНОВЛЕНО"));
      if (hasPayload) {
        const openBtn = element("button", "secondary event-action", "Открыть полностью");
        openBtn.type = "button";
        openBtn.addEventListener("click", () => openHandoffModal([finishEvent], run, "Итог сессии · " + run.title));
        headRow.append(openBtn);
      }
      changelog.replaceChildren(headRow);
      if (hasPayload) {
        changelog.append(element("pre", "session-changelog-body", finishEvent.payload));
      } else {
        const list = element("ul", "session-changelog-list");
        const seen = new Set();
        for (const ev of [...agentOutcomes, ...(finishEvent ? [finishEvent] : [])]) {
          const text = (ev.agent ? actor(ev.agent) + ": " : "") + ev.message;
          if (!seen.has(text)) {
            seen.add(text);
            list.append(element("li", "", text));
          }
        }
        changelog.append(list);
      }
    } else {
      changelog.hidden = true;
      changelog.replaceChildren();
    }
  }
  timeline.replaceChildren(...[...run.events].reverse().map((event) => {
    const row = element("article", "event");
    const kind = event.kind.split("_")[0];
    const glyph = event.kind.endsWith("_failed") ? "!" : ({handoff: "↗", agent: "◎", plugin: "◇", skill: "✦", run: "•"})[kind];
    const icon = element("span", "event-icon " + (event.kind.endsWith("_failed") ? "failed" : kind), glyph);
    icon.setAttribute("aria-hidden", "true");
    const detail = element("div", "event-detail");
    const parties = event.agent ? " · " + actor(event.agent) + (event.target ? " → " + actor(event.target) : "") : "";
    detail.append(element("strong", "", (eventLabels[event.kind] || event.kind) + parties), element("p", "", event.message));
    if (event.resource && (kind === "plugin" || kind === "skill")) {
      const name = kind === "plugin" ? data.plugins[event.resource]?.[0] : data.skills[event.resource];
      detail.append(element("small", "", name || event.resource));
    }
    if (event.kind === "handoff") {
      const btn = element("button", "secondary event-action", event.payload ? "✉ Текст передачи" : "Детали передачи");
      btn.type = "button";
      btn.addEventListener("click", () => openHandoffModal([event], run, actor(event.agent) + " → " + actor(event.target)));
      detail.append(btn);
    } else if (event.payload) {
      const btn = element("button", "secondary event-action", "📄 Подробности / изменения");
      btn.type = "button";
      btn.addEventListener("click", () => openHandoffModal([event], run, (eventLabels[event.kind] || event.kind) + parties));
      detail.append(btn);
    }
    row.append(icon, detail, element("time", "", time(event.time)));
    return row;
  }));
}

function openHandoffModal(handoffs, run, title) {
  const dialog = find("#handoff-modal");
  if (!dialog) return;
  find("#handoff-title").textContent = title || "Передача задачи";
  find("#handoff-meta").textContent = run ? (run.source + " · " + run.title) : "";
  const list = find("#handoff-list");
  list.replaceChildren();
  for (const item of handoffs) {
    const card = element("article", "handoff-item");
    const head = element("div", "handoff-item-head");
    const label = item.target ? (actor(item.agent) + " → " + actor(item.target)) : (item.agent ? actor(item.agent) : "Событие");
    head.append(element("strong", "", label), element("time", "", time(item.time)));
    card.append(head, element("p", "handoff-summary", item.message));
    if (item.payload) {
      const body = element("pre", "handoff-body", item.payload);
      const copy = element("button", "secondary event-action", "Копировать текст");
      copy.type = "button";
      copy.addEventListener("click", async () => {
        try {
          await navigator.clipboard.writeText(item.payload);
          copy.textContent = "Скопировано";
          setTimeout(() => { copy.textContent = "Копировать текст"; }, 1500);
        } catch {
          copy.textContent = "Не удалось скопировать";
        }
      });
      card.append(body, copy);
    } else {
      card.append(element("p", "muted", "Полный текст передачи не записан для этого события."));
    }
    list.append(card);
  }
  dialog.showModal();
}

find("#handoff-close")?.addEventListener("click", () => find("#handoff-modal")?.close());

function renderResources() {
  const container = find("#resource-list");
  if (!container) return;
  const selected = data.runs.find((run) => run.id === selectedRun);
  const relevant = new Map(selected?.events.filter((event) => /^(skill|plugin)_/.test(event.kind))
    .map((event) => [event.kind.split("_")[0] + ":" + event.resource, event.kind]));
  const active = new Set(data.runs.flatMap((run) => run.active.filter(([kind]) => kind !== "agent")
    .map(([kind, , resource]) => kind + ":" + resource)));
  const entries = [
    ...Object.entries(data.plugins).map(([id, [name, origin]]) => ["plugin:" + id, name, origin, "◇"]),
    ...Object.entries(data.skills).map(([id, name]) => ["skill:" + id, name, "Навык", "✦"])
  ];
  const visible = filter === "catalog" ? entries : entries.filter(([key]) => active.has(key) || relevant.has(key));
  container.replaceChildren(...visible.map(([key, name, origin, icon]) => {
    const row = element("article", "resource-row");
    const detail = element("div", "resource-name");
    detail.append(element("strong", "", name), element("small", "", origin));
    const last = relevant.get(key);
    const state = active.has(key) ? "running" : last?.endsWith("_failed") ? "failed" : last ? "done" : "idle";
    row.append(element("span", "resource-icon", icon), detail,
      badge(state, {running: "Сейчас", done: "В журнале", failed: "Ошибка", idle: "Доступен"}[state]));
    return row;
  }));
  if (visible.length === 0) container.append(element("p", "empty", "В этой сессии вызовы навыков и плагинов не зафиксированы. Переключите на «Весь каталог»."));
}

function renderAgents() {
  const grid = find("#agent-grid");
  if (!grid) return;
  const focused = document.activeElement?.dataset.agent;
  const active = new Set(data.runs.flatMap((run) => run.active.filter(([kind]) => kind === "agent").map(([, id]) => id)));
  const enabledCount = data.profiles.filter((p) => p.enabled).length;
  const countEl = find("#agent-count");
  if (countEl) countEl.textContent = enabledCount + " из " + number(data.profiles.length) + " активны";
  grid.replaceChildren(...data.profiles.map((profile) => {
    const card = element("button", "agent-card");
    card.type = "button";
    card.dataset.agent = profile.id;
    const labels = element("div", "agent-labels");
    labels.append(element("strong", "", profile.name), element("small", "", profile.role));
    const state = active.has(profile.id) ? "running" : profile.enabled ? "done" : "idle";
    card.append(element("span", "initials", profile.initials), labels,
      badge(state, active.has(profile.id) ? "В работе" : profile.enabled ? "Активен" : "Выключен"),
      element("span", "chevron", "↗"));
    card.addEventListener("click", () => openProfile(profile.id));
    return card;
  }));
  if (focused) grid.querySelector('[data-agent="' + focused + '"]')?.focus({preventScroll: true});
}

function renderKpis() {
  const health = data.health;
  const healthEl = find("#kpi-health");
  const healthNote = find("#kpi-health-note");
  if (healthEl && healthNote) {
    if (health && health.score != null) {
      const trend = health.trend > 0 ? ("+" + health.trend + "%") : (health.trend < 0 ? (health.trend + "%") : "0%");
      healthEl.textContent = Math.round(health.score) + "%";
      const warnCount = health.preflight_warnings?.length || 0;
      healthNote.textContent = "Тренд " + trend + " · " + (warnCount ? ("Pre-flight: " + warnCount) : "Pre-flight чисто");
    } else {
      healthEl.textContent = "—";
      healthNote.textContent = "Ожидает оценки прогонов";
    }
  }

  const sessions = data.runs.filter((r) => runSessionType(r) === "session");
  const running = data.runs.filter((r) => r.status === "running").length;
  const sessEl = find("#kpi-sessions");
  const sessNote = find("#kpi-sessions-note");
  if (sessEl && sessNote) {
    sessEl.textContent = number(sessions.length);
    sessNote.textContent = running ? ("Сейчас в работе: " + number(running)) : ("Всего прогонов: " + number(data.runs.length));
  }

  const summary = data.cost_summary;
  const totalEl = find("#total-cost");
  const noteEl = find("#total-cost-note");
  if (totalEl && noteEl && summary) {
    const totalTokens = (summary.total_input_tokens || 0) + (summary.total_output_tokens || 0);
    totalEl.textContent = summary.measured_runs ? usd(summary.total_cost_usd) : "$0.00";
    const adv = data.cost_advisor;
    const parts = [number(totalTokens) + " ток."];
    if (adv && adv.saving_pct > 0) parts.push("экономия до -" + adv.saving_pct + "%");
    else parts.push(summary.measured_runs + "/" + summary.total_runs + " замерено");
    noteEl.textContent = parts.join(" · ");
  }

  const collNote = find("#collector-service-note");
  if (collNote && data.collector) {
    const {latest, pending, expected, issue} = data.collector;
    collNote.textContent = issue
      ? "Журнал Collector недоступен"
      : latest
        ? ("Чатов: " + number(latest.checked_chats) + "/" + number(expected) + " · в очереди: " + number(pending) + " · " + time(latest.scan_finished_utc || latest.scan_started_utc))
        : "Сборов пока нет";
  }
}

function renderPricing() {
  const list = find("#pricing-list");
  if (!list || !data.pricing) return;
  list.replaceChildren(...Object.entries(data.pricing).sort(([a], [b]) => a.localeCompare(b)).map(([model, rule]) => {
    const row = element("button", "pricing-row");
    row.type = "button";
    row.title = "Нажмите, чтобы отредактировать тариф";
    row.append(
      element("strong", "", model),
      element("span", "muted", "вх $" + rule.input_usd + " · кеш $" + rule.cached_usd + " · вых $" + rule.output_usd)
    );
    row.addEventListener("click", () => {
      find("#price-model").value = model;
      find("#price-input").value = rule.input_usd;
      find("#price-cached").value = rule.cached_usd;
      find("#price-output").value = rule.output_usd;
    });
    return row;
  }));
}

function render() {
  renderKpis();
  const current = data.runs.find((run) => run.id === selectedRun);
  if (!current) {
    const sessions = data.runs.filter((run) => runSessionType(run) === "session");
    selectedRun = (sessions.find((run) => run.status === "running") || sessions[0] || data.runs.find((run) => run.status === "running") || data.runs[0])?.id;
  }
  renderRuns();
  renderResources();
  renderAgents();
  renderEfficiency();
  renderHealthMemory();
  renderCostAdvisor();
  renderNotifyToggle();
  renderSkillRegistry();
  renderEvalRules();
  renderPricing();
  if (typeof renderWorkflow === "function") renderWorkflow();
}

async function refresh() {
  const request = ++stateRequest;
  try {
    const next = await api("/api/state");
    if (request < latestApplied) return;
    latestApplied = request;
    const changed = JSON.stringify(data) !== JSON.stringify(next);
    data = next;
    const conn = find("#connection");
    if (conn) conn.textContent = "Система на связи";
    find("#server-dot")?.classList.add("online");
    if (changed) render();
  } catch {
    if (request < latestApplied) return;
    const conn = find("#connection");
    if (conn) conn.textContent = "Связь прервана";
    find("#server-dot")?.classList.remove("online");
  }
}

async function openProfile(id) {
  const profile = data.profiles.find((item) => item.id === id);
  const dialog = find("#agent-modal");
  if (!profile || !dialog) return;
  currentProfile = id;
  find("#dialog-title").textContent = profile.name;
  find("#agent-description").textContent = profile.role;
  find("#agent-name").value = profile.name;
  find("#agent-enabled").checked = profile.enabled;
  find("#agent-enabled").disabled = id === "optimizer";
  find("#agent-notes").value = profile.notes;
  find("#agent-instructions").value = profile.instructions;
  find("#profile-status").textContent = "";
  const events = data.runs.flatMap((run) => run.events).filter((item) => item.agent === id || item.target === id)
    .sort((first, second) => second.time.localeCompare(first.time)).slice(0, 4);
  find("#agent-activity").replaceChildren(...(events.length ? events.map((event) =>
    element("li", "", time(event.time) + " · " + event.message)) : [element("li", "", "Событий пока нет")]));
  const det = dialog.querySelector("details");
  if (det) det.open = false;
  find("#playbook").textContent = "Загрузка…";
  dialog.showModal();
  try {
    const result = await api("/api/playbook/" + id);
    if (currentProfile === id) find("#playbook").textContent = result.text;
  } catch {
    if (currentProfile === id) find("#playbook").textContent = "Инструкция недоступна";
  }
}

find("#close-dialog")?.addEventListener("click", () => find("#agent-modal")?.close());
find("#agent-modal")?.addEventListener("close", () => { currentProfile = undefined; });
find("#profile-form")?.addEventListener("submit", async (event) => {
  event.preventDefault();
  const id = currentProfile;
  const button = event.submitter;
  if (button) button.disabled = true;
  try {
    const saved = await api("/api/profiles/" + id, {
      name: find("#agent-name").value, enabled: find("#agent-enabled").checked, notes: find("#agent-notes").value,
      instructions: find("#agent-instructions").value
    });
    if (currentProfile === id) {
      find("#dialog-title").textContent = saved.name;
      find("#profile-status").textContent = "Сохранено";
    }
    await refresh();
  } catch (error) {
    if (currentProfile === id) find("#profile-status").textContent = error.message;
  } finally {
    if (button) button.disabled = false;
  }
});

find("#pricing-form")?.addEventListener("submit", async (event) => {
  event.preventDefault();
  const status = find("#pricing-status");
  try {
    status.textContent = "Сохранение…";
    await api("/api/pricing", {
      model: find("#price-model").value,
      input_usd: Number(find("#price-input").value),
      cached_usd: Number(find("#price-cached").value),
      output_usd: Number(find("#price-output").value)
    });
    status.textContent = "Тариф сохранён";
    await refresh();
  } catch (error) {
    status.textContent = error.message;
  }
});

find("#run-select")?.addEventListener("change", (event) => {
  selectedRun = event.target.value;
  renderRuns();
  renderResources();
});

for (const button of document.querySelectorAll("[data-filter]")) {
  button.addEventListener("click", () => {
    filter = button.dataset.filter;
    for (const other of document.querySelectorAll("[data-filter]")) {
      other.setAttribute("aria-pressed", String(other === button));
    }
    if (data) renderResources();
  });
}

for (const tabBtn of document.querySelectorAll(".audit-tab")) {
  tabBtn.addEventListener("click", () => {
    const targetTab = tabBtn.dataset.tab;
    for (const b of document.querySelectorAll(".audit-tab")) {
      b.setAttribute("aria-selected", String(b === tabBtn));
    }
    for (const pane of document.querySelectorAll(".audit-pane")) {
      pane.hidden = pane.dataset.pane !== targetTab;
    }
  });
}

find("#audit")?.addEventListener("click", async (event) => {
  const button = event.currentTarget;
  const notice = find("#notice");
  button.disabled = true;
  if (notice) notice.hidden = true;
  try {
    const run = await api("/api/audit", {});
    selectedRun = run.id;
    await refresh();
    if (data?.runs.some((item) => item.id === run.id)) {
      selectedRun = run.id;
      renderRuns();
      renderResources();
    }
  } catch (error) {
    if (notice) {
      notice.hidden = false;
      notice.textContent = error.message;
    }
  } finally {
    button.disabled = false;
  }
});

for (const link of document.querySelectorAll("nav a")) {
  link.addEventListener("click", () => {
    find("nav a[aria-current]")?.removeAttribute("aria-current");
    link.setAttribute("aria-current", "page");
  });
}

refresh();
setInterval(refresh, 2000);

function renderEfficiency() {
  const reports = data.runs.filter((run) => run.review);
  const picker = find("#efficiency-select");
  const sessionReports = reports.filter((run) => runSessionType(run) === "session");
  const chosen = reports.find((run) => run.id === selectedReview) || sessionReports[0] || reports[0];
  if (picker && (document.activeElement !== picker || !chosen)) {
    fillRunSelect(picker, reports, {preferred: chosen?.id});
  }
  const metrics = find("#efficiency-metrics");
  const evalsBox = find("#efficiency-evals");
  const assessment = find("#efficiency-assessment");
  const proposals = find("#efficiency-proposals");
  metrics?.replaceChildren();
  evalsBox?.replaceChildren();
  assessment?.replaceChildren();
  proposals?.replaceChildren();
  if (!chosen) {
    const ctx = find("#efficiency-context");
    if (ctx) ctx.textContent = "Оценка появится после первого завершённого прогона.";
    return;
  }
  const report = chosen.review;
  const ctx = find("#efficiency-context");
  if (ctx) ctx.textContent = "[" + chosen.source + "] " + chosen.title + " · " + report.mode;
  const m = report.metrics;
  const ev = report.evals;
  const costLabel = m.cost_usd == null ? "Нет данных" : usd(m.cost_usd) + (m.cost_mode === "estimated" ? " (прайс)" : "");
  const values = [
    ["Eval Score", ev ? ev.score + "% (" + ev.passed + "/" + ev.total + ")" : "—"],
    ["Стоимость", costLabel],
    ["Модель", m.model || "—"],
    ["Входные токены", number(m.input_tokens)],
    ["Выходные токены", number(m.output_tokens)],
    ["Из кеша", number(m.cached_input_tokens)],
    ["Длительность", m.duration_s == null ? "—" : number(m.duration_s) + " с"],
    ["Роли / передачи", number(m.roles) + " / " + number(m.handoffs)],
    ["Вызовы / ошибки", number(m.tool_calls) + " / " + number(m.failures)]
  ];
  for (const [label, value] of values) {
    const card = element("article", "review-metric");
    card.append(element("span", "muted", label), element("strong", "", value));
    metrics?.append(card);
  }
  if (ev && evalsBox) {
    const heading = element("h3", "", "Eval-проверки (ассерты)");
    heading.append(badge(ev.failed_count === 0 ? "done" : "failed", ev.passed + " из " + ev.total + " пройдено"));
    evalsBox.append(heading);
    for (const check of ev.checks) {
      const chip = element("article", "eval-chip " + (check.passed ? "pass" : "fail"));
      const headRow = element("div", "eval-chip-head");
      headRow.append(element("strong", "", (check.passed ? "✓ " : "✕ ") + check.name), badge(check.severity === "P1" && !check.passed ? "failed" : "idle", check.severity));
      chip.append(headRow, element("small", "", check.detail));
      evalsBox.append(chip);
    }
  }
  for (const [label, value] of [
    ["A · Стоимость", report.assessment.cost],
    ["B · Качество", report.assessment.quality],
    ["B · Архитектура", report.assessment.architecture],
    ["Приёмка", report.assessment.verification]
  ]) {
    const card = element("article", "review-assessment-row");
    card.append(element("strong", "", label), element("p", "", value));
    assessment?.append(card);
  }
  if (proposals && report.recommendations?.length) {
    proposals.append(element("h3", "", "Предложения для следующего прогона"));
    for (const item of report.recommendations) {
      const card = element("article", "review-proposal");
      const title = element("div", "review-proposal-title");
      title.append(badge(item.priority === "P1" ? "failed" : "idle", item.priority), element("strong", "", item.axis));
      card.append(title, element("p", "muted", item.evidence), element("p", "", item.action), element("small", "muted", "Критерий проверки · " + item.check));
      proposals.append(card);
    }
  }
}

find("#efficiency-select")?.addEventListener("change", (event) => {
  selectedReview = event.target.value;
  renderEfficiency();
});

function renderEvalRules() {
  const list = find("#eval-rules-list");
  if (!list || !data?.eval_rules) return;
  list.replaceChildren(...Object.entries(data.eval_rules).map(([id, rule]) => {
    const row = element("div", "eval-rule-row");
    const info = element("label", "eval-rule-info");
    const toggle = element("input");
    toggle.type = "checkbox";
    toggle.checked = Boolean(rule.enabled);
    const text = element("div");
    text.append(element("strong", "", rule.name + " (" + rule.severity + ")"), element("small", "", rule.description));
    info.append(toggle, text);
    const controls = element("div", "eval-rule-controls");
    let thresholdInput = null;
    if (rule.threshold != null) {
      thresholdInput = element("input");
      thresholdInput.type = "number";
      thresholdInput.step = id === "max_cost_usd" ? "0.05" : "10";
      thresholdInput.min = "0";
      thresholdInput.value = rule.threshold;
      const saveBtn = element("button", "secondary", "Применить");
      saveBtn.type = "button";
      saveBtn.addEventListener("click", async () => {
        await api("/api/eval-rules", {id, enabled: toggle.checked, threshold: Number(thresholdInput.value)});
        await refresh();
      });
      controls.append(thresholdInput, saveBtn);
    }
    toggle.addEventListener("change", async () => {
      await api("/api/eval-rules", {
        id, enabled: toggle.checked,
        ...(thresholdInput ? {threshold: Number(thresholdInput.value)} : {})
      });
      await refresh();
    });
    row.append(info, controls);
    return row;
  }));
}

function openEfficiency(run) {
  if (run?.review) selectedReview = run.id;
  renderEfficiency();
  location.hash = "efficiency";
}

find("#export-run")?.addEventListener("click", () => {
  if (!selectedRun) return;
  window.open("/api/export/" + encodeURIComponent(selectedRun), "_blank", "noopener");
});

let searchTimer;
find("#trace-search")?.addEventListener("input", (event) => {
  const q = event.target.value.trim();
  const box = find("#search-results");
  clearTimeout(searchTimer);
  if (!q) {
    box.hidden = true;
    box.replaceChildren();
    return;
  }
  searchTimer = setTimeout(async () => {
    try {
      const res = await api("/api/search?q=" + encodeURIComponent(q) + "&limit=20");
      box.hidden = false;
      box.replaceChildren();
      if (!res.results?.length) {
        box.append(element("p", "muted", "Ничего не найдено (" + res.engine.toUpperCase() + ")."));
        return;
      }
      box.append(element("div", "search-meta muted", "Найдено: " + res.results.length + " · движок: " + res.engine.toUpperCase()));
      for (const hit of res.results) {
        const row = element("button", "search-hit");
        row.type = "button";
        const head = element("div", "search-hit-head");
        head.append(element("strong", "", hit.run + " · " + (eventLabels[hit.kind] || hit.kind)), element("time", "", time(hit.time)));
        row.append(head, element("p", "", hit.message));
        if (hit.snippet) row.append(element("small", "muted", hit.snippet));
        row.addEventListener("click", () => {
          if (data?.runs.some((r) => r.id === hit.run)) {
            selectedRun = hit.run;
            renderRuns();
            renderResources();
          }
          box.hidden = true;
        });
        box.append(row);
      }
    } catch (err) {
      box.hidden = false;
      box.replaceChildren(element("p", "error", err.message));
    }
  }, 180);
});

find("#open-diff")?.addEventListener("click", () => {
  if (!data?.runs?.length) return;
  const selA = find("#diff-a");
  const selB = find("#diff-b");
  const items = data.runs.filter((r) => !String(r.id).startsWith("collector-"));
  const fill = (sel, preferred) => {
    sel.replaceChildren(...items.map((r) => {
      const opt = element("option", "", "[" + r.source + "] " + r.title + " · " + time(r.started));
      opt.value = r.id;
      return opt;
    }));
    if (preferred && items.some((r) => r.id === preferred)) sel.value = preferred;
  };
  fill(selA, items[1]?.id || items[0]?.id);
  fill(selB, selectedRun || items[0]?.id);
  find("#diff-result").replaceChildren(element("p", "muted", "Выберите два прогона и нажмите «Сравнить»."));
  find("#diff-modal").showModal();
});
find("#diff-close")?.addEventListener("click", () => find("#diff-modal")?.close());
find("#diff-run")?.addEventListener("click", async () => {
  const a = find("#diff-a").value;
  const b = find("#diff-b").value;
  const box = find("#diff-result");
  try {
    const res = await api("/api/diff?a=" + encodeURIComponent(a) + "&b=" + encodeURIComponent(b));
    box.replaceChildren();
    const grid = element("div", "diff-grid");
    for (const [label, va, vb, d] of [
      ["Статус", res.a.status, res.b.status, ""],
      ["Шагов", res.a.steps, res.b.steps, (res.delta.steps >= 0 ? "+" : "") + res.delta.steps],
      ["Eval %", res.a.eval_score ?? "—", res.b.eval_score ?? "—", res.delta.eval_score == null ? "—" : (res.delta.eval_score >= 0 ? "+" : "") + res.delta.eval_score + "%"],
      ["Стоимость", usd(res.a.metrics.cost_usd), usd(res.b.metrics.cost_usd), res.delta.cost_usd == null ? "—" : (res.delta.cost_usd >= 0 ? "+" : "") + usd(res.delta.cost_usd)],
      ["Длительность (с)", res.a.metrics.duration_s ?? "—", res.b.metrics.duration_s ?? "—", res.delta.duration_s == null ? "—" : (res.delta.duration_s >= 0 ? "+" : "") + res.delta.duration_s + " с"],
      ["Ошибки", res.a.metrics.failures ?? 0, res.b.metrics.failures ?? 0, res.delta.failures == null ? "—" : (res.delta.failures >= 0 ? "+" : "") + res.delta.failures]
    ]) {
      const card = element("article", "diff-card");
      card.append(element("span", "muted", label), element("strong", "", va + " → " + vb), d ? element("small", "", "Δ " + d) : element("small", "", ""));
      grid.append(card);
    }
    box.append(grid);
    if (res.divergence_step) {
      const divBox = element("div", "diff-divergence");
      divBox.append(
        element("strong", "", "Первое расхождение на шаге #" + res.divergence_step),
        element("p", "muted", "A: " + (res.step_a || "(конец прогона)")),
        element("p", "", "B: " + (res.step_b || "(конец прогона)"))
      );
      box.append(divBox);
    } else {
      box.append(element("p", "muted", "Последовательности шагов полностью совпадают."));
    }
  } catch (err) {
    box.replaceChildren(element("p", "error", err.message));
  }
});

function renderHealthMemory() {
  const banner = find("#health-banner");
  const list = find("#failure-memory-list");
  const health = data?.health;
  if (!health) return;
  if (banner) {
    banner.hidden = false;
    const trendText = health.trend > 0 ? ("+" + health.trend + "%") : (health.trend < 0 ? (health.trend + "%") : "0%");
    const statusCls = health.score >= 90 ? "done" : health.score >= 75 ? "running" : "failed";
    const left = element("div", "health-banner-main");
    left.append(
      element("strong", "", "System Health Score: " + health.score + "%"),
      badge(statusCls, "тренд " + trendText + " · сессий: " + health.sessions_scored)
    );
    const right = element("div", "health-banner-warn");
    if (health.preflight_warnings?.length) {
      const top = health.preflight_warnings[0];
      right.append(badge("failed", "Pre-flight ×" + top.count), element("span", "muted", top.title + " — " + top.detail));
    } else {
      right.append(badge("done", "Pre-flight чисто"), element("span", "muted", "Повторяющихся P1-сбоев нет"));
    }
    banner.replaceChildren(left, right);
  }
  if (!list) return;
  const items = health.recurring_failures || [];
  if (!items.length) {
    list.replaceChildren(element("p", "muted", "Открытых повторяющихся сбоев нет."));
    return;
  }
  list.replaceChildren(...items.map((item) => {
    const row = element("div", "eval-rule-row");
    const info = element("div", "eval-rule-info");
    const text = element("div");
    text.append(
      element("strong", "", item.title + " · ×" + item.count + " (" + item.severity + ")"),
      element("small", "", item.detail + " · последний прогон: " + item.last_run)
    );
    info.append(badge(item.severity === "P1" ? "failed" : "running", "×" + item.count), text);
    const btn = element("button", "secondary", "Сбросить");
    btn.type = "button";
    btn.addEventListener("click", async () => {
      await api("/api/failures/resolve", {fingerprint: item.fingerprint});
      await refresh();
    });
    row.append(info, btn);
    return row;
  }));
}

function renderSkillRegistry() {
  const list = find("#skill-registry-list");
  const diffBox = find("#skill-diff-view");
  const items = data?.skill_registry || [];
  if (!list) return;
  if (!items.length) {
    list.replaceChildren(element("p", "muted", "Локальные скиллы .agents/skills не найдены."));
    return;
  }
  list.replaceChildren(...items.map((sk) => {
    const row = element("div", "eval-rule-row");
    const info = element("div", "eval-rule-info");
    const text = element("div");
    const evalStr = sk.avg_eval != null ? (" · avg Eval " + sk.avg_eval + "%") : "";
    text.append(
      element("strong", "", sk.skill + " @" + sk.current_sha),
      element("small", "", "ревизий: " + sk.revisions + " · строк: " + sk.lines + " · прогонов: " + sk.linked_runs + evalStr)
    );
    info.append(badge("idle", "v" + sk.revisions), text);
    const btn = element("button", "secondary", sk.revisions > 1 ? "Показать diff" : "Снимок");
    btn.type = "button";
    btn.addEventListener("click", async () => {
      if (!diffBox) return;
      diffBox.hidden = false;
      diffBox.textContent = "Загрузка…";
      try {
        const res = await api("/api/skills/diff?skill=" + encodeURIComponent(sk.skill));
        const header = res.has_diff
          ? ("--- Diff " + res.skill + ": " + res.from_sha + " → " + res.to_sha + " ---\n")
          : ("--- Снимок " + res.skill + "@" + res.to_sha + " (1 ревизия) ---\n");
        diffBox.textContent = header + res.diff;
      } catch (err) {
        diffBox.textContent = err.message;
      }
    });
    row.append(info, btn);
    return row;
  }));
}

function renderNotifyToggle() {
  const btn = find("#toggle-notify");
  if (!btn || !data?.settings) return;
  const on = Boolean(data.settings.macos_notifications);
  btn.setAttribute("aria-pressed", String(on));
  btn.textContent = on ? "🔔 Уведомления: ВКЛ" : "🔕 Уведомления: ВЫКЛ";
}

find("#toggle-notify")?.addEventListener("click", async () => {
  const cur = Boolean(data?.settings?.macos_notifications ?? true);
  try {
    await api("/api/settings", {macos_notifications: !cur});
    await refresh();
  } catch (err) {
    const notice = find("#notice");
    if (notice) { notice.hidden = false; notice.textContent = err.message; }
  }
});

async function triggerCrossAiHandoff(runId) {
  const targetRun = runId || selectedRun;
  if (!targetRun) return;
  const btn = find("#copy-handoff");
  const prev = btn?.textContent;
  try {
    if (btn) btn.textContent = "Сборка…";
    const res = await api("/api/handoff/" + encodeURIComponent(targetRun), {});
    await navigator.clipboard.writeText(res.markdown);
    if (btn) {
      btn.textContent = res.latest_written ? "✓ Скопировано + LATEST.md" : "✓ Скопировано";
      setTimeout(() => { btn.textContent = prev || "📋 В другой ИИ"; }, 2200);
    }
  } catch (err) {
    if (btn) btn.textContent = prev || "📋 В другой ИИ";
    const notice = find("#notice");
    if (notice) { notice.hidden = false; notice.textContent = "Не удалось собрать handoff: " + err.message; }
  }
}

find("#copy-handoff")?.addEventListener("click", () => triggerCrossAiHandoff(selectedRun));

function renderCostAdvisor() {
  const box = find("#cost-advisor-box");
  const adv = data?.cost_advisor;
  if (!box || !adv) return;
  box.replaceChildren();
  const summary = element("div", "eval-rule-row");
  const info = element("div", "eval-rule-info");
  const txt = element("div");
  txt.append(
    element("strong", "", "Потенциал экономии: " + usd(adv.saving_usd) + " (" + adv.saving_pct + "%)"),
    element("small", "", "Проанализировано сессий: " + adv.analyzed_runs + " · кандидатов на " + adv.economy_model + ": " + adv.candidate_runs + " (" + usd(adv.current_cost_usd) + " → " + usd(adv.projected_cost_usd) + ")")
  );
  info.append(badge(adv.candidate_runs ? "running" : "done", adv.candidate_runs ? ("-" + adv.saving_pct + "%") : "Оптимально"), txt);
  summary.append(info);
  box.append(summary);
  for (const c of (adv.candidates || [])) {
    const row = element("div", "eval-rule-row");
    const ci = element("div", "eval-rule-info");
    const ct = element("div");
    ct.append(
      element("strong", "", "[" + c.source + "] " + c.title),
      element("small", "", c.current_model + " → " + c.suggested_model + " · " + usd(c.current_cost_usd) + " → " + usd(c.projected_cost_usd) + " (экономия " + c.saving_pct + "%)")
    );
    ci.append(badge("idle", "-" + usd(c.saving_usd)), ct);
    row.append(ci);
    box.append(row);
  }
}

function buildCommandItems() {
  const items = [
    {label: "⌘ Открыть Общую схему J.A.R.V.I.S.", hint: "Схема", run: () => { find("#view-mode-system")?.click(); location.hash = "workflow"; }},
    {label: "📋 Передать текущий прогон в другой ИИ (Handoff → буфер + LATEST.md)", hint: "Handoff", run: () => triggerCrossAiHandoff(selectedRun)},
    {label: "⇄ Сравнить два прогона (Run Diff)", hint: "Diff", run: () => find("#open-diff")?.click()},
    {label: "🔥 Переключить режим Flamegraph", hint: "View", run: () => { location.hash = "workflow"; find("#view-mode-flame")?.click(); }},
    {label: "▤ Перейти к пульту устройств (Air / Pro / Chrome / Freefall)", hint: "Deck", run: () => location.hash = "deck"},
    {label: "◈ Перейти к Аудиту и настройкам", hint: "Audit", run: () => location.hash = "efficiency"},
    {label: "🔔 Переключить нативные macOS-уведомления", hint: "macOS", run: () => find("#toggle-notify")?.click()},
    {label: "🔍 Поиск по истории сессий (FTS5)", hint: "Search", run: () => { location.hash = "runs"; requestAnimationFrame(() => find("#trace-search")?.focus()); }}
  ];
  for (const r of (data?.runs || []).filter((x) => runSessionType(x) === "session").slice(0, 15)) {
    items.push({
      label: "[" + r.source + "] " + r.title,
      hint: time(r.ended || r.started),
      run: () => {
        selectedRun = r.id;
        renderRuns();
        renderResources();
        location.hash = "runs";
      }
    });
  }
  return items;
}

function renderCmdkList(query = "") {
  const list = find("#cmdk-list");
  if (!list) return;
  const q = query.trim().toLowerCase();
  const filtered = buildCommandItems().filter((it) => !q || it.label.toLowerCase().includes(q) || it.hint.toLowerCase().includes(q));
  if (!filtered.length) {
    list.replaceChildren(element("p", "muted", "Ничего не найдено."));
    return;
  }
  list.replaceChildren(...filtered.slice(0, 14).map((it) => {
    const btn = element("button", "cmdk-item");
    btn.type = "button";
    btn.append(element("span", "", it.label), element("small", "muted", it.hint));
    btn.addEventListener("click", () => {
      find("#cmdk-modal")?.close();
      it.run();
    });
    return btn;
  }));
}

function openCmdk() {
  const dlg = find("#cmdk-modal");
  const inp = find("#cmdk-input");
  if (!dlg || !inp) return;
  inp.value = "";
  renderCmdkList("");
  dlg.showModal();
  inp.focus();
}

find("#open-cmdk")?.addEventListener("click", openCmdk);
find("#cmdk-close")?.addEventListener("click", () => find("#cmdk-modal")?.close());
find("#cmdk-input")?.addEventListener("input", (e) => renderCmdkList(e.target.value));
find("#cmdk-input")?.addEventListener("keydown", (e) => {
  if (e.key === "Enter") {
    e.preventDefault();
    find("#cmdk-list .cmdk-item")?.click();
  }
});
document.addEventListener("keydown", (e) => {
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
    e.preventDefault();
    const dlg = find("#cmdk-modal");
    if (dlg?.open) dlg.close();
    else openCmdk();
  }
});

async function checkDifyConnection() {
  const status = find("#dify-status");
  const link = find("#dify-open");
  if (!status || !link) return;
  status.textContent = "Проверяем локальное соединение…";
  link.hidden = true;
  try {
    const response = await fetch("/api/dify/status", {cache: "no-store"});
    if (!response.ok) throw new Error("status");
    const data = await response.json();
    const localUrl = typeof data.url === "string" && /^http:\/\/127\.0\.0\.1:\d+$/.test(data.url);
    if (data.reachable && localUrl) {
      status.textContent = "Локальный HTTP-сервис доступен. Проверьте, что это Dify.";
      link.href = data.url;
      link.hidden = false;
    } else {
      status.textContent = data.configured ? "Локальный сервис недоступен: " + data.url : "Проверьте настройку порта Dify.";
    }
  } catch {
    status.textContent = "Не удалось проверить соединение с Control.";
  }
}
find("#dify-check")?.addEventListener("click", checkDifyConnection);
checkDifyConnection();

let tgToken = null;
let tgReviewToken = null;
let tgPoll = null;
async function tgRequest(path, body) {
  const options = body === undefined ? {cache: "no-store"} : {
    method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)
  };
  const response = await fetch("/api/telegram/" + path, options);
  const value = await response.json();
  if (!response.ok) throw new Error(value.error || "Ошибка запроса");
  return value;
}
function tgMessage(message) { find("#tg-message").textContent = message; }
function tgHidePreview() {
  tgToken = null;
  find("#tg-preview").hidden = true;
  find("#tg-consent").checked = false;
  find("#tg-run").disabled = true;
  find("#tg-excerpts").replaceChildren();
}
async function tgRefresh() {
  try {
    const data = await tgRequest("workspace");
    const last = data.latest;
    find("#tg-collection").textContent = last ? last.chats + " чатов · " + last.errors + " ошибок" : "Нет данных";
    find("#tg-time").textContent = last?.finished ? new Date(last.finished).toLocaleString("ru-RU") : "";
    find("#tg-pending").textContent = data.counts.pending ?? 0;
    find("#tg-reviewed").textContent = data.reviewed;
    find("#tg-cli").textContent = data.auth === "signed_in" ? "Вход выполнен" :
      data.auth === "signed_out" ? "Нужен вход" : data.cli_found ? "Статус неизвестен" : "Не найден";
    find("#tg-auth-note").textContent = data.auth === "signed_in" ?
      "Antigravity готов к подготовке пакета. Отправка требует проверки фрагментов." :
      "Для входа откройте Терминал и выполните ~/.local/bin/agy login. Затем обновите статус.";
    find("#tg-preview-btn").disabled = data.auth !== "signed_in";
    const list = find("#tg-proposals");
    find("#tg-review-btn").disabled = !data.recent.some(item => item.decision === "pending");
    list.replaceChildren();
    for (const item of data.recent) {
      const card = element("article", "tg-item");
      card.append(element("small", "muted", item.kind + " · " + item.decision),
                  element("p", "", item.summary));
      if (item.verification) card.append(element("p", "muted", "Codex · " + item.verification));
      for (const [decision, label] of [["accepted", "Принять"], ["rejected", "Отклонить"], ["pending", "На проверку"]]) {
        if (decision === item.decision) continue;
        const button = element("button", "secondary", label);
        button.type = "button";
        button.addEventListener("click", async () => {
          try { await tgRequest("decision", {id: item.id, decision}); await tgRefresh(); }
          catch (e) { tgMessage(e.message); }
        });
        card.append(button);
      }
      list.append(card);
    }
    if (!data.recent.length) list.append(element("p", "muted", "Предложений пока нет."));
    const job = data.jobs.at(-1);
    if (job) {
      tgMessage(job.status === "running" ? job.provider + " проверяет пакет…" :
        job.status === "done" ? job.provider + " завершил работу. Проверьте предложения." : job.error);
      if (job.status === "running" && !tgPoll) {
        tgPoll = setTimeout(() => { tgPoll = null; tgRefresh(); }, 3000);
      }
    }
  } catch (e) { tgMessage("Не удалось загрузить состояние: " + e.message); }
}
find("#tg-refresh")?.addEventListener("click", tgRefresh);
find("#tg-preview-btn")?.addEventListener("click", async () => {
  tgHidePreview();
  try {
    const data = await tgRequest("preview", {});
    if (!data.items.length) { tgMessage("Нет новых сообщений для анализа."); return; }
    tgToken = data.token;
    for (const item of data.items) find("#tg-excerpts").append(element("div", "tg-item", item.text));
    find("#tg-preview").hidden = false;
    tgMessage("");
  } catch (e) { tgMessage(e.message); }
});
find("#tg-consent")?.addEventListener("change", e => { find("#tg-run").disabled = !e.target.checked || !tgToken; });
find("#tg-cancel")?.addEventListener("click", tgHidePreview);
find("#tg-run")?.addEventListener("click", async () => {
  if (!tgToken || !find("#tg-consent").checked) return;
  const token = tgToken;
  tgHidePreview();
  try { await tgRequest("analyze", {token}); await tgRefresh(); }
  catch (e) { tgMessage(e.message); }
});
tgRefresh();

function tgHideReview() {
  tgReviewToken = null;
  find("#tg-review-preview").hidden = true;
  find("#tg-review-consent").checked = false;
  find("#tg-review-run").disabled = true;
  find("#tg-review-items").replaceChildren();
}
find("#tg-review-btn")?.addEventListener("click", async () => {
  tgHideReview();
  try {
    const data = await tgRequest("review-preview", {});
    if (!data.items.length) { tgMessage("Нет предложений для проверки."); return; }
    tgReviewToken = data.token;
    for (const item of data.items) {
      find("#tg-review-items").append(element("div", "tg-item",
        "Источник: " + item.source + "\nПредложение: " + item.summary));
    }
    find("#tg-review-preview").hidden = false;
  } catch (e) { tgMessage(e.message); }
});
find("#tg-review-consent")?.addEventListener("change", e => {
  find("#tg-review-run").disabled = !e.target.checked || !tgReviewToken;
});
find("#tg-review-cancel")?.addEventListener("click", tgHideReview);
find("#tg-review-run")?.addEventListener("click", async () => {
  if (!tgReviewToken || !find("#tg-review-consent").checked) return;
  const token = tgReviewToken;
  tgHideReview();
  try { await tgRequest("review", {token}); await tgRefresh(); }
  catch (e) { tgMessage(e.message); }
});
