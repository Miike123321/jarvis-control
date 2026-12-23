/* Local JARVIS topology HUD. All server-provided strings are textContent, never HTML. */
(function (global) {
  "use strict";

  const MAX_NODES = 160, MAX_CATALOG_ITEMS = 400, MAX_EDGES = 400;
  const POLL_MS = 12000;
  const NS = "http://www.w3.org/2000/svg";
  const labels = Object.freeze({
    online: ["ready", "Готов"], ok: ["ready", "Готов"], ready: ["ready", "Готов к запуску"],
    connected: ["ready", "Подключён"], available: ["ready", "Доступен"], verified: ["ready", "Проверен"],
    running: ["running", "В работе"], active: ["running", "В работе"],
    busy: ["running", "Занят"], starting: ["running", "Запуск"],
    blocked: ["blocked", "Блокировка"], error: ["blocked", "Ошибка"],
    failed: ["blocked", "Ошибка"], degraded: ["caution", "Ограничен"],
    partial: ["caution", "Частично готов"], installed: ["caution", "Установлен · не проверен"], configured: ["caution", "Настроен · не проверен"], enabled: ["caution", "Включён в настройках"], cached: ["caution", "Кэширован · не проверен"], present: ["caution", "Код / навык найден"], optional: ["caution", "Опционально"], warning: ["caution", "Требует внимания"],
    waiting: ["caution", "Ожидание"], needs_check: ["caution", "Нужна проверка"],
    needs_approval: ["caution", "Ждёт решения"], pending: ["caution", "Ожидание"],
    paused: ["offline", "Пауза"], offline: ["offline", "Не в сети"],
    disabled: ["offline", "Отключён"], not_configured: ["offline", "Не настроен"],
    unconfigured: ["offline", "Не настроен"], not_connected: ["offline", "Не подключён"], stopped: ["offline", "Остановлен"], absent: ["offline", "Отсутствует"], not_ready: ["caution", "Не готов"],
    unavailable: ["offline", "Недоступен"], unknown: ["unknown", "Не подтверждён"], not_verified: ["unknown", "Не подтверждён"], not_tested: ["unknown", "Не проверен"]
  });
  const clean = (value, max) => typeof value === "string" ? value.trim().slice(0, max) : "";
  function describeState(state) {
    const key = clean(state, 48).toLowerCase().replace(/[- ]+/g, "_");
    const v = Object.hasOwn(labels, key) ? labels[key] : labels.unknown;
    return { kind: v[0], label: v[1] };
  }
  function safeLink(link) {
    const href = clean(link, 120);
    // Topology is navigation only: no external URLs, action routes or javascript.
    return /^\/?#[A-Za-z][A-Za-z0-9_-]{0,69}$/.test(href) ? href : "";
  }
  function normalizeTopology(raw) {
    if (!raw || typeof raw !== "object" || !Array.isArray(raw.nodes)) return null;
    const seen = new Set(), nodes = [];
    for (const item of raw.nodes.slice(0, MAX_NODES)) {
      if (!item || typeof item !== "object") continue;
      const id = clean(item.id, 100), label = clean(item.label, 100);
      if (!/^[A-Za-z0-9_.:-]{1,100}$/.test(id) || !label || seen.has(id)) continue;
      seen.add(id);
      const state = describeState(item.state);
      const evidence = clean(item.evidence, 180) || (Array.isArray(item.evidence)
        ? item.evidence.slice(0, 2).map(x => clean(x, 90)).filter(Boolean).join(" · ") : "");
      nodes.push({ id, label, evidence, state: state.kind, status: state.label, link: safeLink(item.link) });
    }
    const checked = raw.checked_at;
    let ms = typeof checked === "number" && Number.isFinite(checked) ? (checked > 1e12 ? checked : checked * 1000)
      : typeof checked === "string" ? Date.parse(checked) : NaN;
    if (!Number.isFinite(ms) || ms <= 0 || ms > 8.64e15) ms = null;
    const counts = { ready: 0, running: 0, blocked: 0, caution: 0, offline: 0, unknown: 0 };
    for (const node of nodes) counts[node.state] += 1;
    const catalogs = [];
    let catalogTruncated = false;
    if (Array.isArray(raw.catalogs)) {
      const groups = new Set();
      for (const c of raw.catalogs.slice(0, 12)) {
        if (!c || typeof c !== "object") continue;
        const provider = clean(c.provider, 60), label = clean(c.label, 100);
        if (!provider || !label || groups.has(provider)) continue;
        groups.add(provider);
        const items = [], names = new Set();
        if (Array.isArray(c.items)) {
          if(c.items.length>MAX_CATALOG_ITEMS)catalogTruncated=true;
          for (const i of c.items.slice(0,MAX_CATALOG_ITEMS)) {
            if (!i || typeof i !== "object")continue;
            const name=clean(i.name,100), kind=clean(i.kind,60);
            if(!name||names.has(name+"|"+kind))continue;names.add(name+"|"+kind);
            const state=describeState(i.state);
            items.push({name,kind,state:state.kind,status:state.label});
          }
        }
        catalogs.push({provider,label,items,note:clean(c.note,230),available:Array.isArray(c.items)});
      }
    }
    const edges=[], edgeIds=new Set();
    if(Array.isArray(raw.edges))for(const e of raw.edges.slice(0,MAX_EDGES)){
      if(!e||typeof e!=="object")continue;
      const from=clean(e.from||e.source,100),to=clean(e.to||e.target,100);
      if(!seen.has(from)||!seen.has(to)||from===to)continue;
      const kind=clean(e.kind,70),label=clean(e.label,130),k=from+"|"+to+"|"+kind+"|"+label;
      if(edgeIds.has(k))continue;edgeIds.add(k);
      const state=describeState(e.state);edges.push({from,to,kind,label,state:state.kind,status:state.label});
    }
    return { nodes, counts, work:raw.work&&typeof raw.work==="object"?{local:Number.isInteger(raw.work.local_running)&&raw.work.local_running>=0?raw.work.local_running:null,dot:raw.work.dot_known&&Number.isInteger(raw.work.dot_running)&&raw.work.dot_running>=0?raw.work.dot_running:null}:null, checkedAt: ms, catalogs, edges, edgesKnown:Array.isArray(raw.edges),
      catalogsKnown:Array.isArray(raw.catalogs),
      truncated:raw.nodes.length>MAX_NODES||catalogTruncated||(Array.isArray(raw.edges)&&raw.edges.length>MAX_EDGES) };
  }
  const timeLabel = ms => ms === null ? "Время среза не передано"
    : new Intl.DateTimeFormat("ru-RU", { hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false }).format(ms);

  const el = (tag, cls, value) => {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (value !== undefined) e.textContent = String(value);
    return e;
  };
  const shape = (tag, attrs, parent) => {
    const n = document.createElementNS(NS, tag);
    for (const [key, val] of Object.entries(attrs || {})) n.setAttribute(key, String(val));
    if (parent) parent.append(n);
    return n;
  };
  function polar(x, y, r, deg) {
    const a = deg * Math.PI / 180;
    return [x + Math.cos(a) * r, y + Math.sin(a) * r];
  }
  function arc(x, y, r, from, to) {
    const a = polar(x, y, r, from), b = polar(x, y, r, to);
    return "M " + a.join(" ") + " A " + r + " " + r + " 0 " + (Math.abs(to - from) > 180 ? 1 : 0) + " 1 " + b.join(" ");
  }
  function circle(g, r, attrs = {}) {
    return shape("circle", { cx: 200, cy: 150, r, fill: "none", ...attrs }, g);
  }
  function radial(g, id, stops) {
    const grad = shape("radialGradient", { id, cx: ".5", cy: ".5", r: ".5" }, g);
    for (const [offset, color, opacity] of stops)
      shape("stop", { offset, "stop-color": color, "stop-opacity": opacity }, grad);
  }
  function hologram() {
    const svg = shape("svg", { viewBox: "0 0 400 300", class: "jo-sphere-svg", "aria-hidden": "true", focusable: "false" });
    const defs = shape("defs", {}, svg);
    radial(defs, "jo-surface", [["0%", "#e7a54f", .2], ["52%", "#ba6d24", .12], ["85%", "#f9b94e", .15], ["100%", "#070d14", 0]]);
    radial(defs, "jo-halo", [["0%", "#d48c38", .22], ["42%", "#955c1f", .13], ["100%", "#edb250", 0]]);
    radial(defs, "jo-eye", [["0%", "#fff7d7", 1], ["24%", "#ffe3a1", 1], ["55%", "#e49b35", .88], ["100%", "#9a4815", .12]]);
    circle(svg, 145, { fill: "url(#jo-halo)" });
    circle(svg, 113, { fill: "url(#jo-surface)", stroke: "#f0b761", "stroke-width": .9, opacity: .78 });
    circle(svg, 130, { stroke: "#dba75a", "stroke-width": .6, opacity: .32 });
    circle(svg, 138, { stroke: "#5f9b9e", "stroke-width": .7, "stroke-dasharray":"2 8", opacity: .55 });
    circle(svg, 145, { stroke: "#f0b761", "stroke-width": .7, "stroke-dasharray":"32 11 3 15", opacity: .4 });

    // Fine static calibration marks: alternating major/minor logarithmic-looking ticks.
    const ticks = shape("g", { class: "jo-ticks" }, svg);
    for (let i = 0; i < 76; i += 1) {
      const angle = i * 360 / 76;
      const p = polar(200,150, i % 5 === 0 ? 126 : 130, angle), q = polar(200,150, 135, angle);
      shape("line",{ x1:p[0],y1:p[1],x2:q[0],y2:q[1],stroke: i%5===0 ? "#f8d18b" : "#b77f47",
        "stroke-width": i%5===0 ? 1.2 : .65, opacity: i%5===0 ? .8 : .5 },ticks);
    }
    const grid = shape("g", { class:"jo-globe-grid", stroke:"#eab669", fill:"none", "stroke-width": .7, opacity:.55 },svg);
    for (const [rx, ry, a] of [[109,32,0],[109,65,0],[109,95,0],[32,109,0],[65,109,0],[93,109,0],[112,46,38],[112,46,-38]])
      shape("ellipse",{cx:200,cy:150,rx,ry,transform:"rotate("+a+" 200 150)","stroke-dasharray": ry===95 ? "5 7":"none"},grid);
    for (const y of [89,119,181,211]) {
      const half = Math.sqrt(113*113-(y-150)*(y-150));
      shape("ellipse",{cx:200,cy:y,rx:half,ry:17,stroke:"#a87840","stroke-width":.55,opacity:.55},grid);
    }

    // Three low-cost, slowly counter-rotating circuit shells. Their tilted ellipses
    // suggest a three-dimensional lattice without WebGL or per-frame JS.
    const outer = shape("g", { class:"jo-orbit-spin jo-orbit-spin-a" },svg);
    for (const [r, start, end, width] of [[139,-70,38,2],[139,107,168,1.2],[124,20,89,1.6],[124,185,300,1.5],[146,60,98,.8],[146,210,280,.8]]) {
      shape("path",{d:arc(200,150,r,start,end),stroke:"#ffd184",fill:"none","stroke-width":width,"stroke-linecap":"round",opacity:.78},outer);
    }
    circle(outer,119,{stroke:"#f8c26d","stroke-width":1.7,"stroke-dasharray":"12 7 2 24",opacity:.8});
    circle(outer,101,{stroke:"#ffb64d","stroke-width":1.2,"stroke-dasharray":"2 5 11 18",opacity:.7});
    for (const deg of [-36,88,167,258]) {
      const [x,y] = polar(200,150,139,deg);
      shape("circle",{cx:x,cy:y,r:2.6,fill:"#fff0b6",class:"jo-orbit-node"},outer);
    }
    const crossing = shape("g", { class:"jo-orbit-spin jo-orbit-spin-b" },svg);
    for (const [a, ry, opacity] of [[-29,60,.78],[29,60,.55],[64,38,.65],[-64,38,.75]]) {
      shape("ellipse",{cx:200,cy:150,rx:120,ry,transform:"rotate("+a+" 200 150)",stroke:"#ffc36a",
        fill:"none","stroke-width":1.35,"stroke-dasharray":"34 12 3 10",opacity},crossing);
    }
    const core = shape("g",{class:"jo-core"},svg);
    for (const [r,w,d,opacity] of [[72,.8,"2 7",.6],[61,2,"15 10 2 5",.9],[48,.8,"none",.8],[42,2,"13 5",.9],[34,1,"none",.8],[27,.6,"4 3",1]])
      circle(core,r,{stroke:"#ffc978","stroke-width":w,"stroke-dasharray":d,opacity});
    const iris = shape("g",{class:"jo-orbit-spin jo-orbit-spin-c"},core);
    for(const [r,a,b] of [[54,-80,-12],[54,100,184],[37,5,90],[37,185,267]])
      shape("path",{d:arc(200,150,r,a,b),stroke:"#fff0c5",fill:"none","stroke-width":1.8,"stroke-linecap":"round"},iris);
    circle(core,19,{fill:"url(#jo-eye)",stroke:"#ffe5a0","stroke-width":1.3});
    circle(core,7,{fill:"#fff9e2",stroke:"#ffda90","stroke-width":1.4});
    shape("path",{d:"M 177 150 H 164 M 223 150 H 236 M 200 127 V 114 M 200 173 V 186",
      fill:"none",stroke:"#ffd184","stroke-width":1.1,opacity:.95},core);

    // Fixed peripheral circuit traces and brackets, not fake live data.
    const hud = shape("g",{stroke:"#79bfd0",fill:"none","stroke-width":.75,opacity:.55},svg);
    for (const d of ["M 21 55 V 38 H 80","M 379 55 V 38 H 320","M 21 245 V 262 H 80","M 379 245 V 262 H 320",
        "M 34 107 H 55 L 70 122", "M 366 107 H 345 L 330 122","M 34 193 H 55 L 70 178","M 366 193 H 345 L 330 178"])
      shape("path",{d},hud);
    return svg;
  }

  function mount(host) {
    if (!host || host.dataset.orbitMounted === "true") return;
    host.dataset.orbitMounted = "true";
    const section = el("section","jarvis-orbit");
    section.setAttribute("aria-label","Системный контур JARVIS");
    const top = el("div","jo-main");
    const visual = el("div","jo-visual");
    const trigger = el("button","jo-trigger"); trigger.type="button";
    trigger.setAttribute("aria-expanded","false"); trigger.setAttribute("aria-controls","jarvis-orbit-lanes");
    trigger.setAttribute("aria-label","Развернуть состояние модулей JARVIS");
    const visor = el("div","jo-visor");
    visor.append(el("span","jo-visor-label","CORE / 01"),el("span","jo-visor-label","HOLOGRAPHIC INTERFACE"));
    const caption = el("span","jo-sphere-caption","Нажмите, чтобы раскрыть контур");
    trigger.append(visor,hologram(),caption); visual.append(trigger);
    const meta = el("div","jo-meta");
    const eyebrow = el("div","jo-eyebrow","J.A.R.V.I.S. / SYSTEM CORE");
    const headline = el("h2","jo-headline","Системный контур");
    const sub = el("p","jo-subtitle","Локальная топология и состояние модулей.");
    const counters = el("div","jo-counters"); counters.setAttribute("aria-label","Сводка состояний");
    const details = el("p","jo-readout","Получаю подтверждённый срез…"); details.setAttribute("role","status");
    meta.append(eyebrow,headline,sub,counters,details);
    top.append(visual,meta);
    const expand = el("div","jo-expand"); expand.id="jarvis-orbit-lanes";
    expand.setAttribute("aria-hidden","true"); expand.inert = true;
    const body = el("div","jo-expand-body");
    const laneHeader = el("div","jo-lane-header");
    const laneTitle=el("h3","","Модули системы");
    const laneTools=el("div","jo-lane-tools");
    const laneDesc=el("span","jo-lane-desc","Последовательность обзора · переходы к разделам, без запуска действий");
    const lanePrev=el("button","jo-lane-scroll","←"), laneNext=el("button","jo-lane-scroll","→");
    lanePrev.type="button";laneNext.type="button";lanePrev.setAttribute("aria-label","Предыдущие модули");laneNext.setAttribute("aria-label","Следующие модули");
    laneTools.append(laneDesc,lanePrev,laneNext);laneHeader.append(laneTitle,laneTools);
    const list = el("div","jo-lanes"); list.setAttribute("role","list");
    const scrollLane=dir=>list.scrollBy({left:dir*Math.round(list.clientWidth*.72),behavior:global.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches?"auto":"smooth"});
    lanePrev.addEventListener("click",()=>scrollLane(-1));laneNext.addEventListener("click",()=>scrollLane(1));
    const scrollButtons=()=>{lanePrev.disabled=list.scrollLeft<=4;laneNext.disabled=list.scrollLeft+list.clientWidth>=list.scrollWidth-4};
    list.addEventListener("scroll",scrollButtons,{passive:true});
    const relations=el("section","jo-relations"); relations.setAttribute("aria-label","Связи модулей");
    const plugins=el("section","jo-catalogs"); plugins.setAttribute("aria-label","Подключения и плагины моделей");
    body.append(laneHeader,list,relations,plugins); expand.append(body); section.append(top,expand); host.replaceChildren(section);

    let expanded=false, fetching=false, model=null, signature="", inventorySignature="", stale=true, staleReason="Топология не подтверждена", lastReadout="";
    function setTabStops() {
      for(const a of list.querySelectorAll("a")) a.tabIndex=expanded?0:-1;
      lanePrev.tabIndex=laneNext.tabIndex=expanded?0:-1;
      for(const s of plugins.querySelectorAll("summary")) s.tabIndex=expanded?0:-1;
    }
    function toggle() {
      expanded=!expanded;
      section.classList.toggle("jo-expanded",expanded);
      trigger.setAttribute("aria-expanded",String(expanded));
      trigger.setAttribute("aria-label",expanded?"Свернуть состояние модулей JARVIS":"Развернуть состояние модулей JARVIS");
      caption.textContent=expanded?"Нажмите, чтобы свернуть контур":"Нажмите, чтобы раскрыть контур";
      expand.setAttribute("aria-hidden",String(!expanded));
      expand.inert=!expanded; setTabStops(); global.requestAnimationFrame(scrollButtons);
    }
    trigger.addEventListener("click",toggle);
    function stat(title,value,kind) {
      const a=el("div","jo-stat"); a.dataset.state=kind;
      const inner=el("span","jo-stat-value",value); a.append(inner,el("span","jo-stat-label",title)); return a;
    }
    function showCounters(data) {
      if(!data) {
        counters.replaceChildren(stat("Подтверждено","—","unknown"),stat("Локально","—","unknown"),stat("Dot","—","unknown"),stat("Внимание","—","unknown"));
        return;
      }
      const c=data.counts, attention=c.blocked+c.caution+c.offline+c.unknown;
      counters.replaceChildren(stat("Готово",c.ready+"/"+data.nodes.length,"ready"),
        stat("Локально в работе",data.work?.local??c.running,"running"),stat("Dot в работе",data.work?.dot??"—",data.work?.dot>0?"running":"unknown"),stat("Внимание",attention,attention?"caution":"ready"));
    }
    function updateReadout(text) {
      if (text!==lastReadout){lastReadout=text;details.textContent=text;}
    }
    function buildCards(data) {
      const next=JSON.stringify(data.nodes);
      if(next===signature)return;
      signature=next;
      const active=document.activeElement?.dataset?.moduleId;
      const scroll=list.scrollLeft;
      const out=document.createDocumentFragment();
      if (!data.nodes.length) out.append(el("p","jo-empty","Подтверждённых модулей пока нет."));
      for (const [i,node] of data.nodes.entries()) {
        const card=el("article","jo-lane-card"); card.dataset.state=node.state; card.setAttribute("role","listitem");
        const cap=el("div","jo-lane-cap");
        const marker=el("span","jo-state-dot"); marker.setAttribute("aria-hidden","true");
        const badge=el("span","jo-module-badge"); badge.append(marker,el("span","",node.status));
        cap.append(el("span","jo-lane-index",String(i+1).padStart(2,"0")),badge);
        card.append(cap,el("h4","jo-module-title",node.label),el("p","jo-module-evidence",node.evidence||"Сведения о проверке не переданы."));
        if(node.link){const a=el("a","jo-module-link","Открыть модуль ↗"); a.href=node.link;a.dataset.moduleId=node.id;
          a.setAttribute("aria-label","Открыть "+node.label);card.append(a);}
        else card.append(el("span","jo-module-no-link","Раздел недоступен"));
        out.append(card);
      }
      list.replaceChildren(out); list.scrollLeft=scroll; setTabStops(); global.requestAnimationFrame(scrollButtons);
      if(active){for(const a of list.querySelectorAll("a"))if(a.dataset.moduleId===active){a.focus({preventScroll:true});break;}}
    }
    function drawInventory(data) {
      const sig=JSON.stringify([data.catalogs,data.catalogsKnown,data.edges,data.edgesKnown,data.nodes.map(n=>[n.id,n.label])]);
      if(sig===inventorySignature)return;
      inventorySignature=sig;
      const open = new Set([...plugins.querySelectorAll("details[open]")].map(n=>n.dataset.provider));
      relations.replaceChildren(el("h3","jo-subheading","Связи модулей"));
      const map=new Map(data.nodes.map(n=>[n.id,n.label]));
      if(!data.edgesKnown)relations.append(el("p","jo-empty","Сведения о связях не переданы. Линия выше показывает порядок просмотра, не исполнительный маршрут."));
      else if(!data.edges.length)relations.append(el("p","jo-empty","Подтверждённых связей в срезе нет."));
      else {
        const grid=el("div","jo-relation-grid");
        for(const e of data.edges){
          const row=el("article","jo-relation");row.dataset.state=e.state;
          const path=el("div","jo-relation-path");path.append(el("strong","",map.get(e.from)),el("span","jo-relation-arrow","→"),el("strong","",map.get(e.to)));
          const badge=el("span","jo-module-badge",e.status);
          row.append(path,el("span","jo-relation-note",e.label||e.kind||"Связь из карты"),badge);grid.append(row);
        }
        relations.append(grid);
      }
      plugins.replaceChildren(el("h3","jo-subheading","ChatGPT, Gemini и другие подключения"));
      if(!data.catalogsKnown||!data.catalogs.length){plugins.append(el("p","jo-empty","Каталоги плагинов не подтверждены."));return;}
      const groups=el("div","jo-catalog-grid");
      for(const c of data.catalogs){
        const d=el("details","jo-catalog-card");d.dataset.provider=c.provider;d.open=open.has(c.provider);
        const summary=el("summary","jo-catalog-summary");
        const stats=c.available?String(c.items.length)+" записей":"Каталог не подтверждён";
        const good=c.items.filter(i=>i.state==="ready").length;
        const text=el("span","jo-catalog-name",c.label);
        const side=el("span","jo-catalog-count",stats+(good?" · "+good+" доступны":""));
        summary.append(text,side);d.append(summary);
        if(c.note)d.append(el("p","jo-catalog-note",c.note));
        const inventory=el("div","jo-plugin-list");
        if(!c.items.length)inventory.append(el("p","jo-empty",c.available?"В срезе нет записей.":"Нет подтверждённого списка."));
        for(const i of c.items){
          const row=el("article","jo-plugin-item");row.dataset.state=i.state;
          const label=el("div","jo-plugin-name");label.append(el("strong","",i.name));
          if(i.kind)label.append(el("small","",i.kind));
          const badge=el("span","jo-module-badge");const marker=el("span","jo-state-dot");marker.setAttribute("aria-hidden","true");
          badge.append(marker,el("span","",i.status));row.append(label,badge);inventory.append(row);
        }
        d.append(inventory);groups.append(d);
      }
      plugins.append(groups);setTabStops();
    }
    function draw() {
      section.classList.toggle("jo-stale",stale);
      if(!model){
        showCounters(null);
        section.dataset.coreState="unknown";
        if (stale) updateReadout(staleReason+" · повторю проверку автоматически");
        if(!list.children.length)list.append(el("p","jo-empty","Нет подтверждённого среза топологии."));
        return;
      }
      // Last confirmed readings remain visible, explicitly labelled stale and dimmed.
      section.dataset.fridayState=stale?"unknown":(model.nodes.find(n=>n.id==="qwen")?.state||"unknown");section.dataset.coreState=stale?"unknown":model.counts.running?"running":model.counts.blocked?"blocked":model.counts.ready?"ready":"unknown";
      showCounters(model); laneTitle.textContent="Модули системы · "+model.nodes.length; buildCards(model); drawInventory(model);
      const ts=timeLabel(model.checkedAt);
      updateReadout((stale?"Последний доступный срез · "+staleReason+" · ":"Срез подтверждён · ")+ts+(model.truncated?" · выборка ограничена":""));
    }
    showCounters(null);
    async function refresh() {
      if(fetching||document.hidden||!host.isConnected||(document.body.dataset.page && document.body.dataset.page!=="overview"))return;
      fetching=true;
      const controller=new AbortController(), timeout=setTimeout(()=>controller.abort(),7000);
      try {
        const response=await fetch("/api/system/topology",{cache:"no-store",credentials:"same-origin",signal:controller.signal});
        if(!response.ok)throw new Error("topology unavailable");
        const next=normalizeTopology(await response.json()); if(!next)throw new Error("invalid topology");
        model=next;stale=next.checkedAt===null||Date.now()-next.checkedAt>60000||next.checkedAt-Date.now()>30000;
        staleReason=next.checkedAt===null?"Время проверки не передано":"Требуется свежая проверка";draw();
      } catch (_) {stale=true;staleReason="Связь недоступна";draw();}
      finally {clearTimeout(timeout);fetching=false;}
    }
    const live = () => { if(!document.hidden)refresh(); };
    document.addEventListener("visibilitychange",live);
    global.addEventListener("hashchange",live);
    const timer=global.setInterval(()=>{
      if(!host.isConnected){global.clearInterval(timer);document.removeEventListener("visibilitychange",live);global.removeEventListener("hashchange",live);}
      else refresh();
    },POLL_MS);
    draw();refresh();
  }
  const api={describeState,safeLink,normalizeTopology};
  if(typeof module!=="undefined"&&module.exports)module.exports=api;
  if(typeof document!=="undefined"){
    const ready=()=>mount(document.getElementById("jarvis-orbit-home"));
    if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",ready,{once:true});
    else ready();
  }
})(typeof window!=="undefined"?window:globalThis);
