"use strict";
(() => {
  const byId = id => document.getElementById(id);
  const make = (tag, cls, text) => {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text != null) node.textContent = text;
    return node;
  };
  let portfolio;
  let preferences = {projects:{},order:[],mode:"priority"};
  let editing = null, saving = false;
  let discussions = {projects:{}};
  const discussion = id => discussions.projects[id] || {};
  const safeLink = url => {
    try { const u = new URL(url); return u.protocol === "https:" && !u.username && !u.password; }
    catch { return false; }
  };
  const pref = id => preferences.projects[id] || {priority:"",pin:"none",stage:"",task:"",done:[]};
  const pinRank = p => ({top:0,none:1,bottom:2})[pref(p.id).pin] ?? 1;
  const priorityRank = p => ({high:0,medium:1,"":2,low:3})[pref(p.id).priority || ""] ?? 2;
  function ordered() {
    const order = preferences.order || [];
    const rank = id => { const i = order.indexOf(id); return i < 0 ? 10000 : i; };
    return [...portfolio.projects].sort((a,b) => pinRank(a)-pinRank(b) ||
      (preferences.mode === "manual" ? rank(a.id)-rank(b.id) : priorityRank(a)-priorityRank(b)) ||
      priorityRank(a)-priorityRank(b) || rank(a.id)-rank(b.id));
  }
  async function persist(next) {
    if (saving) throw Error("Сохранение уже идёт");
    saving = true;
    try {
      const response = await fetch("/api/projects/preferences", {
        method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(next)
      });
      const result = await response.json();
      if (!response.ok) throw Error(result.error || "Не удалось сохранить настройки");
      preferences = result;
      byId("project-sort").value = preferences.mode;
      renderProjects();
    } finally { saving = false; }
  }
  function copyPrefs() { return JSON.parse(JSON.stringify(preferences)); }
  function message(text) {
    const box = byId("portfolio-message");
    box.hidden = false; box.textContent = text;
  }
  async function move(id, direction) {
    const all = ordered(), index = all.findIndex(p=>p.id===id);
    const neighbor = all.slice(index+1).find(p=>pinRank(p)===pinRank(all[index]));
    const before = all.slice(0,index).reverse().find(p=>pinRank(p)===pinRank(all[index]));
    const other = direction > 0 ? neighbor : before;
    if (!other) return;
    const next = copyPrefs();
    const ids = all.map(p=>p.id), j = ids.indexOf(other.id);
    [ids[index],ids[j]] = [ids[j],ids[index]];
    next.order = ids; next.mode = "manual";
    try { await persist(next); } catch (error) { message(error.message); }
  }
  function edit(id) {
    editing = id;
    const p = portfolio.projects.find(x=>x.id===id), f = pref(id);
    byId("edit-title").textContent = "№ " + id + " · " + p.name;
    byId("edit-priority").value = f.priority || "";
    byId("edit-pin").value = f.pin || "none";
    byId("edit-stage").value = f.stage || "";
    byId("edit-task").value = f.task || "";
    byId("edit-error").textContent = "";
    byId("project-editor").showModal();
  }
  const date = stamp => {
    const d = new Date(stamp);
    return Number.isNaN(d.getTime()) ? "—" : new Intl.DateTimeFormat("ru", {
      timeZone: "Europe/Kyiv", day: "numeric", month: "short", year: "numeric"
    }).format(d);
  };
  const safeDoc = url => {
    try {
      const u = new URL(url);
      return u.protocol === "https:" && u.hostname === "docs.google.com" && u.pathname.startsWith("/document/d/");
    } catch { return false; }
  };
  const today = () => new Intl.DateTimeFormat("sv-SE",{timeZone:"Europe/Kyiv",year:"numeric",month:"2-digit",day:"2-digit"}).format(new Date());
  function focusState() {
    const f = preferences.focus;
    return f && f.date === today() ? f : {date:today(),ids:[],done:[]};
  }
  async function toggleFocus(id) {
    const next = copyPrefs(), f = JSON.parse(JSON.stringify(focusState()));
    if (f.ids.includes(id)) {
      f.ids = f.ids.filter(x=>x!==id); f.done = f.done.filter(x=>x!==id);
    } else {
      if (f.ids.length >= 5) { message("В фокусе уже 5 проектов. Уберите один из фокуса."); return; }
      f.ids.push(id);
    }
    next.focus = f;
    try { await persist(next); } catch (error) { message(error.message); }
  }
  function openProject(p){
    if(!p)return;
    if(window.JarvisProjectWorkspace)window.JarvisProjectWorkspace.open(p,discussion(p.id),pref(p.id),portfolio.readAt,{onConfigure:edit,onWait:editWaiting,onFocus:toggleFocus,isFocused:()=>focusState().ids.includes(p.id),onCloseWait:(id,key)=>waitingPatch(id,{waitingClose:[key]}),getCurrent:()=>({d:discussion(p.id),f:pref(p.id)})});
    else message("Рабочее пространство недоступно");
  }
  function jump(id) {openProject(portfolio.projects.find(x=>x.id===id))}
  function jumpButton(id, label) {
    const btn = make("button","daily-project-link",label);
    btn.type = "button"; btn.addEventListener("click",()=>jump(id));
    return btn;
  }
  let waitingEdit = null;
  function editWaiting(id, item = null) {
    waitingEdit = {project:id,id:item?.id || "w_" + crypto.randomUUID().replaceAll("-","").slice(0,20)};
    byId("waiting-title").textContent = "Ожидание · № " + id;
    byId("waiting-what").value = item?.what || "";
    byId("waiting-who").value = item?.who || "";
    byId("waiting-since").value = item?.since || "";
    byId("waiting-followup").value = item?.followup || "";
    byId("waiting-error").textContent = "";
    byId("waiting-editor").showModal();
  }
  async function waitingPatch(id, patch) {
    const response = await fetch("/api/projects/waiting",{
      method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({project:id,patch})
    });
    const result = await response.json();
    if (!response.ok) throw Error(result.error || "Не удалось сохранить ожидание");
    discussions.projects[id] = result;
    renderProjects();
  }
  function renderDaily() {
    const focus = focusState(), focusList = byId("focus-list"), waitList = byId("waiting-list");
    focusList.replaceChildren(); waitList.replaceChildren();
    byId("focus-count").textContent = focus.ids.length + " / 5";
    if (!focus.ids.length) focusList.append(make("p","daily-empty","На сегодня ничего не выбрано."));
    for (const id of focus.ids) {
      const p = portfolio.projects.find(x=>x.id===id);
      if (!p) continue;
      const row = make("div","daily-row");
      const check = make("input"); check.type = "checkbox"; check.checked = focus.done.includes(id);
      check.setAttribute("aria-label","Выполнено · " + p.name);
      check.addEventListener("change",async()=>{
        const next = copyPrefs(), f = JSON.parse(JSON.stringify(focusState()));
        f.done = check.checked ? [...new Set([...f.done,id])] : f.done.filter(x=>x!==id);
        next.focus = f;
        try { await persist(next); } catch (error) { check.checked = !check.checked; message(error.message); }
      });
      const body = make("div","daily-row-body");
      body.append(jumpButton(id,"№ " + id + " · " + p.name));
      body.append(make("span","daily-sub",pref(id).task || discussion(id).task || p.action));
      row.append(check,body); focusList.append(row);
    }
    let count = 0;
    for (const p of portfolio.projects) {
      for (const item of discussion(p.id).waiting || []) {
        if (item.status !== "open") continue;
        count++;
        const row = make("div","daily-row"), body = make("div","daily-row-body");
        body.append(jumpButton(p.id,"№ " + p.id + " · " + p.name));
        body.append(make("span","daily-sub",item.what + " · " + (item.who || "От кого уточнить")));
        const dates = [item.since ? "С " + item.since : "", item.followup ? "Проверить " + item.followup : ""].filter(Boolean);
        if (dates.length) body.append(make("span","daily-sub",dates.join(" · ")));
        const actions = make("div","waiting-actions");
        const change = make("button","card-control","Изменить"); change.type = "button";
        change.addEventListener("click",()=>editWaiting(p.id,item));
        const close = make("button","card-control","Закрыть"); close.type = "button";
        close.addEventListener("click",async()=>{
          try { await waitingPatch(p.id,{waitingClose:[item.id]}); } catch (error) { message(error.message); }
        });
        actions.append(change,close); body.append(actions); row.append(body); waitList.append(row);
      }
    }
    byId("waiting-count").textContent = String(count);
    if (!count) waitList.append(make("p","daily-empty","Открытых ожиданий нет."));
  }
  function renderProjects() {
    if (!portfolio) return;
    renderDaily();
    const grid = byId("project-grid");
    const query = byId("project-search").value.trim().toLocaleLowerCase("ru");
    const showDeferred = byId("show-deferred").checked;
    const deferred = p => p.deferUntil && new Date(p.deferUntil).getTime() > Date.now();
    const available = ordered().filter(p => showDeferred || !deferred(p));
    const matches = available.filter(p => [p.id,p.name,p.status,p.owner,p.related].join(" ").toLocaleLowerCase("ru").includes(query));
    byId("project-count").textContent = "· " + matches.length;
    const expanded=new Set([...grid.querySelectorAll(".project-more[open]")].map(el=>el.closest(".project-card").id));
    grid.replaceChildren();
    if (!matches.length) grid.append(make("p","empty-projects","По вашему запросу проектов нет."));
    for (const p of matches) {
      const card = make("article","project-card");
      card.id = "project-" + p.id;
      card.tabIndex=0;card.setAttribute("aria-label","Открыть проект "+p.name);
      card.addEventListener("click",e=>{if(!e.target.closest("button,a,input,select,textarea,label,summary,details")&&!window.getSelection()?.toString())openProject(p)});
      card.addEventListener("keydown",e=>{if(e.target===card&&["Enter"," "].includes(e.key)){e.preventDefault();openProject(p)}});
      const top = make("div","project-meta");
      const f = pref(p.id), d = discussion(p.id);
      top.append(make("span","project-id","№ " + p.id), make("span","project-status",f.stage || d.stage || (deferred(p) ? "Отложен до января" : p.status)));
      card.append(top,make("h3","",p.name));
      const controls = make("div","card-controls");
      const configure = make("button","card-control","Настроить");
      configure.type = "button"; configure.addEventListener("click",()=>edit(p.id));
      controls.append(configure);
      const workspaceButton = make("button","project-open","Открыть проект →");
      workspaceButton.type = "button"; workspaceButton.addEventListener("click",()=>openProject(p));
      const focusButton = make("button","card-control",focusState().ids.includes(p.id) ? "Из фокуса" : "В фокус");
      focusButton.type = "button"; focusButton.addEventListener("click",()=>toggleFocus(p.id));
      controls.append(focusButton);
      const waitButton = make("button","card-control","Жду ответа");
      waitButton.type = "button"; waitButton.addEventListener("click",()=>editWaiting(p.id));
      controls.append(waitButton);
      const pinNames = {top:"↑ Закреплён сверху",bottom:"↓ Закреплён снизу"};
      if (pinNames[f.pin]) controls.append(make("span","personal-tag",pinNames[f.pin]));
      if (f.priority) controls.append(make("span","personal-tag",{high:"Высокий",medium:"Средний",low:"Низкий"}[f.priority]));
      for (const [dir,label] of [[-1,"Выше"],[1,"Ниже"]]) {
        const button = make("button","card-control",label);
        button.type = "button";
        button.addEventListener("click",()=>move(p.id,dir));
        controls.append(button);
      }
      const more=make("details","project-more");more.append(make("summary","","Управление и детали"),controls);
      const next = make("div","project-next");
      next.append(make("span","project-label",(f.task || d.task) ? "Моя задача" : "Следующий шаг · подсказка"),make("p","",f.task || d.task || p.action));
      card.append(next);
      if ((d.checklist || []).length) {
        const checklist = make("div","spec-checklist");
        checklist.append(make("span","project-label","Чек-лист"));
        for (const {id:key,text:label,url} of d.checklist) {
          const row = make("div","spec-row");
          const checkbox = make("input"); checkbox.type = "checkbox";
          checkbox.checked = (f.done || []).includes(key);
          checkbox.setAttribute("aria-label","Прочитано · " + label);
          checkbox.addEventListener("change",async () => {
            const next = copyPrefs(), entry = {...pref(p.id)};
            const done = new Set(entry.done || []);
            if (checkbox.checked) done.add(key); else done.delete(key);
            entry.done = [...done]; next.projects[p.id] = entry;
            try { await persist(next); } catch (error) { checkbox.checked = !checkbox.checked; message(error.message); }
          });
          if (safeLink(url)) {
            const link = make("a","project-link",label + " ↗");
            link.href = url; link.target = "_blank"; link.rel = "noopener noreferrer";
            row.append(checkbox,link);
          } else {
            const caption = make("label","",label);
            const checkboxId = "check-" + p.id + "-" + key;
            checkbox.id = checkboxId; caption.htmlFor = checkboxId;
            row.append(checkbox,caption);
          }
          checklist.append(row);
        }
        more.append(checklist);
      }
      const related = make("div","project-related");
      related.append(make("span","project-label","С чем связано"),make("p","",d.related || p.related));
      more.append(related);
      if (d.updatedAt) more.append(make("small","discussion-date","Обсуждение · " + date(d.updatedAt)));
      const footer = make("div","project-footer");
      if (safeDoc(p.passport)) {
        const link = make("a","project-link","Паспорт проекта ↗");
        link.href = p.passport;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        footer.append(link);
      }
      const details = make("details","project-details");
      details.append(make("summary","","Детали"));
      const info = make("div","project-info");
      for (const [label,value] of [["Этап Реестра",p.status],["Приёмка",p.owner],["Источник задачи",p.origin],["Дедлайн",p.deadline],["Приоритет",p.priority]]) {
        if (value != null && value !== "" && value !== "-----") info.append(make("span","project-label",label),make("p","",String(value)));
      }
      details.append(info);
      footer.append(details);
      more.append(footer);more.open=expanded.has(card.id);card.append(workspaceButton,more);
      grid.append(card);
    }
  }
  async function loadProjects() {
    try {
      const response = await fetch("/api/projects", {cache:"no-store"});
      if (!response.ok) throw Error();
      const value = await response.json();
      if (!Array.isArray(value.projects)) throw Error();
      portfolio = value;
      const registry=byId("registry-link");
      if(registry&&safeLink(value.source)){registry.href=value.source;registry.hidden=false;}
      const prefsResponse = await fetch("/api/projects/preferences",{cache:"no-store"});
      if (!prefsResponse.ok) throw Error();
      preferences = await prefsResponse.json();
      const discussionResponse = await fetch("/api/projects/discussions",{cache:"no-store"});
      if (!discussionResponse.ok) throw Error();
      discussions = await discussionResponse.json();
      byId("project-sort").value = preferences.mode || "priority";
      byId("portfolio-date").textContent = "Срез Реестра · " + date(value.readAt);
      renderProjects();
      if (!loadProjects.deepLinkHandled) {
        loadProjects.deepLinkHandled = true;
        const requested = new URLSearchParams(location.search).get("project");
        const match = requested && portfolio.projects.find(p => p.id === requested);
        if (match && (!location.hash || location.hash === "#overview") && window.JarvisProjectWorkspace) openProject(match);
      }
    } catch {
      byId("portfolio-date").textContent = "Срез недоступен";
      byId("project-grid").replaceChildren(make("p","empty-projects","Не удалось загрузить проекты. Обновите страницу."));
    }
  }
  byId("waiting-cancel").addEventListener("click",()=>byId("waiting-editor").close());
  byId("waiting-form").addEventListener("submit",async e=>{
    e.preventDefault();
    const item = {id:waitingEdit.id,what:byId("waiting-what").value,who:byId("waiting-who").value,
      since:byId("waiting-since").value,followup:byId("waiting-followup").value};
    try {
      await waitingPatch(waitingEdit.project,{waitingUpsert:[item]});
      byId("waiting-editor").close();
    } catch (error) { byId("waiting-error").textContent = error.message; }
  });
  byId("project-sort").addEventListener("change",async e => {
    const next = copyPrefs(); next.mode = e.target.value;
    if (next.mode === "manual" && !next.order.length && portfolio) next.order = ordered().map(p=>p.id);
    try { await persist(next); } catch (error) { byId("project-sort").value = preferences.mode; message(error.message); }
  });
  byId("edit-cancel").addEventListener("click",()=>byId("project-editor").close());
  byId("project-edit-form").addEventListener("submit",async e => {
    e.preventDefault();
    const next = copyPrefs();
    next.projects[editing] = {...pref(editing),priority:byId("edit-priority").value,
      pin:byId("edit-pin").value,stage:byId("edit-stage").value,task:byId("edit-task").value};
    try { await persist(next); byId("project-editor").close(); }
    catch (error) { byId("edit-error").textContent = error.message; }
  });
  byId("project-search").addEventListener("input",renderProjects);
  byId("show-deferred").addEventListener("change",renderProjects);
  byId("refresh-projects").addEventListener("click", async () => {
    const button = byId("refresh-projects"), message = byId("portfolio-message");
    button.disabled = true;
    message.hidden = false;
    message.textContent = "Читаю Реестр…";
    try {
      const response = await fetch("/api/projects/refresh", {
        method:"POST", headers:{"Content-Type":"application/json"}, body:"{}"
      });
      const result = await response.json();
      if (!response.ok) throw Error(result.error || "Не удалось обновить Реестр.");
      portfolio = result;
      const registry=byId("registry-link");
      if(registry&&safeLink(result.source)){registry.href=result.source;registry.hidden=false;}
      byId("portfolio-date").textContent = "Срез Реестра · " + date(result.readAt);
      renderProjects();
      message.textContent = "Реестр обновлён.";
    } catch (error) {
      message.textContent = error.message || "Не удалось обновить Реестр.";
    } finally { button.disabled = false; }
  });
  loadProjects();
  let checkingDiscussions = false;
  setInterval(async () => {
    if (!portfolio || checkingDiscussions || saving || byId("project-editor").open || byId("waiting-editor").open) return;
    checkingDiscussions = true;
    try {
      const response = await fetch("/api/projects/discussions",{cache:"no-store"});
      if (!response.ok) return;
      const next = await response.json();
      if (JSON.stringify(next) !== JSON.stringify(discussions)) {
        discussions = next;
        renderProjects();
      }
    } catch {} finally { checkingDiscussions = false; }
  }, 10000);

  const toggle = byId("activity-toggle"), panel = byId("activity-panel");
  function closePanel() { panel.hidden = true; toggle.setAttribute("aria-expanded","false"); }
  toggle.addEventListener("click", () => {
    panel.hidden = !panel.hidden;
    toggle.setAttribute("aria-expanded",String(!panel.hidden));
  });
  document.addEventListener("click", e => { if (!e.target.closest(".activity-wrap")) closePanel(); });
  document.addEventListener("keydown", e => { if (e.key === "Escape") closePanel(); });
  let previous = "";
  function activity() {
    const online = byId("server-dot").classList.contains("online");
    const runs = online && typeof data !== "undefined" ? (data.runs || []).filter(r => r.status === "running" && r.session_type === "session") : [];
    const recent = runs.filter(r => {
      const age = Date.now() - Date.parse(r.ended || r.started);
      return Number.isFinite(age) && age >= 0 && age < 15 * 60 * 1000;
    });
    const label = !online ? "Нет связи" : recent.length ? "В работе · " + recent.length : runs.length ? "Незавершено · " + runs.length : "Ожидание";
    const signature = JSON.stringify([label,runs.map(r=>[r.id,r.title,r.active,r.ended])]);
    if (signature === previous) return;
    previous = signature;
    toggle.classList.toggle("is-active",!!recent.length);
    byId("activity-label").textContent = label;
    const list = byId("activity-list");
    list.replaceChildren();
    if (!runs.length) list.append(make("p","activity-muted",online ? "Активных сессий в журнале нет." : "Control недоступен."));
    for (const r of runs) {
      const item = make("div","activity-item");
      item.append(make("b","",r.title || "Сессия"),make("span","activity-muted",r.source || "Control"));
      if (!recent.includes(r)) item.append(make("span","activity-muted","Давно не было событий"));
      for (const [kind,agent,resource] of r.active || []) {
        const type = {agent:"Исполнитель",skill:"Навык",plugin:"Интеграция"}[kind] || kind;
        item.append(make("span","activity-step",type + " · " + (resource || agent || "запущен")));
      }
      list.append(item);
    }
  }
  activity();
  setInterval(activity,2000);
})();
