"use strict";
(()=>{
 const root=typeof document!=="undefined"?document.getElementById("system-live-topology"):null;if(!root)return;
 const labels={online:"В сети",offline:"Не в сети",partial:"Частично / проверка",blocked:"Ограничен / блокировка",running:"В работе",optional:"Не требуется",ready:"Готов локально",unknown:"Не подтверждено"};
 const lanes=[["ТОЧКИ ВХОДА",["control","gateway","watch","telegram"]],["МОДЕЛИ",["qwen","codex","gemini"]],["КОНВЕЙЕР И КОНТРОЛЬ",["roles","quality","efficiency","recovery-u"]],["ИСТОЧНИКИ И ИНСТРУМЕНТЫ",["dot","drive","sheets","docs","freefall","desktop-commander","chrome","dify"]]];
 const e=(tag,cls,txt)=>{const a=document.createElement(tag);if(cls)a.className=cls;if(txt!==undefined)a.textContent=String(txt);return a};
 let busy=false,checking=false,last=null;
 function render(d){
  last=d;root.replaceChildren();const header=e("div","topology-head"),title=e("div");title.append(e("p","topology-kicker","LIVE / РЕАЛЬНОЕ СОСТОЯНИЕ"),e("h2","","Карта работающей системы"),e("p","muted","Связи показывают маршруты исполнения; статус берётся из локальных проверок, а не из схемы."));
  const actions=e("div","topology-actions"),refresh=e("button","secondary","Обновить"),limits=e("button","secondary",checking?"Проверяем лимиты…":"Проверить лимиты");refresh.type=limits.type="button";refresh.onclick=()=>load(true);limits.disabled=checking;limits.onclick=async()=>{checking=true;render(last);try{const r=await fetch("/api/system/limits",{method:"POST",headers:{"Content-Type":"application/json"},body:"{}"});if(!r.ok)throw Error();await load(true)}catch{root.prepend(e("p","pc-error","Лимиты не удалось проверить."))}finally{checking=false;if(last)render(last)}};actions.append(refresh,limits);header.append(title,actions);root.append(header);
  const checks=e("div","topology-actions");for(const [kind,label] of [["sheets","Проверить реестр"],["docs","Проверить паспорт проекта"]]){const b=e("button","secondary",label);b.type="button";b.onclick=async()=>{b.disabled=true;try{const id=new URLSearchParams(location.search).get("project");if(kind==="docs"&&!id)throw Error("Откройте конкретный проект");const r=await fetch("/api/system/source-check",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(kind==="docs"?{kind,project_id:id}:{kind})});const x=await r.json();if(!r.ok||x.status!=="connected")throw Error("Чтение не подтверждено: проверьте отдельное разрешение Google.");await load(true)}catch(err){checks.append(e("p","pc-error",err.message))}finally{b.disabled=false}};checks.append(b)}root.append(checks);
  const map=new Map((d.nodes||[]).map(x=>[x.id,x]));const status=e("div","topology-pulse");const active=(d.nodes||[]).filter(x=>["online","running"].includes(x.state)).length;status.append(e("span","topology-beacon","●"),e("strong","",active+"/"+(d.nodes||[]).length+" подтверждено онлайн"),e("span","muted","Проверено "+new Date(d.checked_at*1000).toLocaleTimeString("ru",{timeZone:"Europe/Kyiv",hour12:false})));root.append(status);
  const board=e("div","topology-board");for(const [name,ids] of lanes){const lane=e("section","topology-lane");lane.append(e("p","topology-lane-label",name));const cardbox=e("div","topology-cardbox");for(const id of ids){const x=map.get(id);if(!x)continue;const card=e(x.link?"a":"article","topology-card "+x.state);if(x.link)card.href=x.link;const head=e("div","topology-card-head");if(x.id==="telegram"){const orb=e("span","jo-friend-icon jarvis-mini-target is-friday");orb.setAttribute("aria-hidden","true");head.append(orb)}head.append(e("strong","",x.label),e("span","topology-badge",labels[x.state]||"Не проверено"));card.append(head,e("p","",x.evidence));cardbox.append(card)}lane.append(cardbox);board.append(lane)}root.append(board);
  const catalogs=e("div","topology-catalogs");for(const g of d.catalogs||[]){const d0=e("details","topology-catalog");d0.append(e("summary","",g.label+" · "+(g.items||[]).length),e("p","muted",g.note||""));const grid=e("div","topology-plugin-grid");for(const item of g.items||[]){const it=e("div","topology-plugin");it.append(e("strong","",item.name),e("span","muted",({enabled:"включён",disabled:"выключен",cached:"в кэше",configured:"настроен",present:"код / навык найден"}[item.state]||"не проверен")+" · "+item.kind));grid.append(it)}d0.append(grid);catalogs.append(d0)}root.append(catalogs);
  const route=e("div","topology-route");route.append(e("strong","","Как проходит задача"),e("span","","Вход → AUTO / очереди → Qwen или Codex / Gemini → независимая проверка → решение владельца → разрешённые операции"));root.append(route);
  const qs=d.qwen?.sources||{};if(Object.keys(qs).length){const q=e("div","topology-route");q.append(e("strong","","Общий Qwen · источники"),e("span","",Object.entries(qs).map(([k,v])=>k+": "+(v.done||0)+" выполнено, "+(v.queued||0)+" в очереди").join("  ·  ")));root.append(q)}
 }
 async function load(force=false){if(busy||(!force&&(location.hash!=="#workflow"||document.hidden)))return;busy=true;try{const r=await fetch("/api/system/topology",{cache:"no-store"});if(!r.ok)throw Error();render(await r.json())}catch{root.replaceChildren(e("p","pc-error","Живая диагностика недоступна. Не считаю модули подключёнными."))}finally{busy=false}}
 document.getElementById("legacy-workflow")?.addEventListener("toggle",()=>{if(document.getElementById("legacy-workflow")?.open&&typeof fitGraph==="function")requestAnimationFrame(fitGraph)});
 window.addEventListener("hashchange",()=>load());load();setInterval(()=>load(),15000);
})();

/* U: read-only bounded recovery journal. Only GET; never infer a fix. */
(function(global){
 "use strict";
 const states={observing:"Обнаружено · проверка",repairing:"Восстановление",deferred:"Ожидает повторной проверки",blocked:"Требуется решение",failed:"Не восстановлено",recovered:"Восстановление подтверждено",healthy:"Исправен"};
 const daemonLabels={online:"Наблюдает",offline:"Не в сети",unknown:"Не подтверждён"};
 const clean=(v,max=260)=>typeof v==="string"?v.replace(/[\x00-\x1f\x7f]/g," ").trim().slice(0,max):"";
 const time=v=>typeof v==="number"?(v>1e12?v:v*1000):typeof v==="string"?Date.parse(v):NaN;
 const number=v=>Number.isInteger(v)&&v>=0?Math.min(v,100000):null;
 function normalizeRecovery(raw,now=Date.now(),forceStale=false){
  const checked=time(raw?.checked_at),fresh=!forceStale&&Number.isFinite(checked)&&checked<=now+10000&&now-checked<=120000;
  const incidents=Array.isArray(raw?.incidents)?raw.incidents.slice(0,100).filter(x=>x&&typeof x==="object"&&Object.hasOwn(states,x.state)).map(x=>({
   service:clean(x.service,80),label:clean(x.label,80)||clean(x.service,80)||"Компонент",state:x.state,reason:clean(x.reason),
   failures:number(x.failures),attempts:number(x.attempts),next_retry:time(x.next_retry),updated_at:time(x.updated_at),requires_user:x.requires_user===true
  })):[];
  const actions=Array.isArray(raw?.actions)?raw.actions.slice(0,100).filter(x=>x&&typeof x==="object").map(x=>({service:clean(x.service,80),action:clean(x.action,150),result:clean(x.result,200),at:time(x.at)})).filter(x=>x.action||x.result):[];
  const state=fresh&&Object.hasOwn(daemonLabels,raw?.state)?raw.state:"unknown";
  const count=(key,fallback)=>number(raw?.summary?.[key])??fallback;
  const summary={active:count("active",incidents.filter(x=>["observing","repairing","deferred","failed"].includes(x.state)).length),blocked:count("blocked",incidents.filter(x=>x.state==="blocked").length),recovered:count("recovered",incidents.filter(x=>x.state==="recovered").length)};
  return {state,checked,fresh,enabled:typeof raw?.enabled==="boolean"?raw.enabled:null,incidents,actions,summary};
 }
 if(typeof module==="object"&&module.exports)module.exports.normalizeRecovery=normalizeRecovery;
 if(typeof document==="undefined")return;
 const topology=document.getElementById("system-live-topology"),home=document.getElementById("jarvis-orbit-home");
 if(!topology&&!home)return;
 const el=(tag,cls,txt)=>{const x=document.createElement(tag);if(cls)x.className=cls;if(txt!==undefined)x.textContent=txt;return x};
 const box=el("section","u-recovery"),mini=el("section","u-home");box.id="recovery-u-panel";mini.id="recovery-u-home";
 topology?.insertAdjacentElement("beforebegin",box);home?.insertAdjacentElement("afterend",mini);
 let last=null,busy=false,timer=0,loadError=false;
 const labelTime=x=>Number.isFinite(x)?new Intl.DateTimeFormat("ru-RU",{hour:"2-digit",minute:"2-digit",second:"2-digit"}).format(x):"не подтверждено";
 function title(m){
  if(!m.fresh||m.state==="unknown")return "Статус U не подтверждён";
  if(m.state==="offline")return "U не в сети";
  if(m.enabled===false)return "U отключён";
  if(m.incidents.some(x=>x.state==="repairing"))return "U восстанавливает сервис";
  if(m.summary.blocked>0)return "U: требуется решение";
  if(m.summary.active>0)return "U проверяет инциденты";
  return "U наблюдает за системой";
 }
 function tone(m){if(!m.fresh||m.state!=="online"||m.enabled===false)return "unknown";if(m.incidents.some(x=>x.state==="repairing"))return "repairing";if(m.summary.blocked>0)return "blocked";if(m.summary.active>0)return "observing";return "healthy"}
 function render(){
  const m=normalizeRecovery(last,Date.now(),loadError),current=title(m),style=tone(m);
  const journalWasOpen=box.querySelector(".u-journal")?.open, refreshHadFocus=document.activeElement?.classList.contains("u-refresh");
  box.dataset.state=mini.dataset.state=style;box.replaceChildren();mini.replaceChildren();
  const icon=()=>el("span","u-symbol","U"),head=el("header","u-head"),names=el("div","u-title");
  names.append(el("p","u-kicker","U / AUTONOMOUS RECOVERY"),el("h2","",current),el("p","u-muted",m.fresh?(m.enabled===false?"Восстановление выключено.": "Безопасные действия по разрешённым сценариям. Авторизация и лимиты не обходятся."):"Свежий срез недоступен. Последние известные записи не являются текущим статусом."));
  const refresh=el("button","secondary u-refresh","Обновить журнал");refresh.type="button";refresh.onclick=()=>load(true);
  head.append(icon(),names,refresh);box.append(head);
  const stats=el("div","u-stats");
  for(const [n,label] of [[m.summary.active,"В работе / ожидании"],[m.summary.blocked,"Требуют решения"],[m.summary.recovered,"Подтверждённые восстановления"]]){
   const item=el("div","u-stat");item.append(el("strong","",m.fresh?String(n):"—"),el("small","",label));stats.append(item)}
  box.append(stats,el("p","u-timestamp",Number.isFinite(m.checked)?"Срез: "+labelTime(m.checked)+(m.fresh?"":" · устарел"):(loadError?"Проверка не удалась":"Ожидаем свежий срез")));
  const list=el("div","u-incidents");
  const sortOrder={repairing:0,blocked:1,failed:2,observing:3,deferred:4,recovered:5,healthy:6};
  const shown=m.incidents.filter(x=>x.state!=="healthy").sort((a,b)=>sortOrder[a.state]-sortOrder[b.state]||(b.updated_at||0)-(a.updated_at||0)).slice(0,12);
  if(!shown.length)list.append(el("p","u-muted",m.fresh&&m.state==="online"?"Открытых инцидентов нет в журнале U. Это не подтверждает состояние всех внешних сервисов.":"Инциденты пока не подтверждены."));
  for(const i of shown){const item=el("article","u-incident "+i.state),row=el("div","u-incident-head");row.append(el("strong","",i.label),el("span","u-pill",states[i.state]));item.append(row);
   if(i.reason)item.append(el("p","",i.reason));
   const details=[];if(i.failures!==null)details.push("Сбоев: "+i.failures);if(i.attempts!==null)details.push("Попыток: "+i.attempts);if(Number.isFinite(i.next_retry)&&i.state==="deferred")details.push("Следующая проверка: "+labelTime(i.next_retry));if(Number.isFinite(i.updated_at))details.push("Обновлено: "+labelTime(i.updated_at));
   if(details.length)item.append(el("small","u-muted",details.join(" · ")));
   if(i.requires_user||i.state==="blocked")item.append(el("p","u-manual","Автоматические действия остановлены. Уточните указанный блокер; подтверждение, учётные данные и лимиты не обходятся."));
   list.append(item)}
  box.append(el("h3","","Инциденты"),list);
  const journal=el("details","u-journal");journal.open=journalWasOpen??m.incidents.some(x=>x.state==="repairing");journal.append(el("summary","","Журнал действий U · "+m.actions.length));
  if(!m.actions.length)journal.append(el("p","u-muted","Нет записанных действий."));
  for(const a of m.actions.sort((a,b)=>(b.at||0)-(a.at||0)).slice(0,12)){const item=el("div","u-action");item.append(el("time","",labelTime(a.at)),el("strong","",a.service||"Сервис"),el("span","",a.action||"Действие не указано"),el("p","u-muted",a.result||"Результат не подтверждён"));journal.append(item)}
  box.append(journal);
  const link=el("a","u-open","Открыть журнал U →");link.href="#workflow";link.onclick=()=>setTimeout(()=>box.scrollIntoView({block:"start",behavior:global.matchMedia?.("(prefers-reduced-motion: reduce)").matches?"instant":"smooth"}),120);
  const miniName=el("div","u-home-title");miniName.append(el("strong","",current),el("small","u-muted",m.fresh?m.summary.active+" активных · "+m.summary.blocked+" требуют решения · "+m.summary.recovered+" восстановлено":"Нет свежего среза"));mini.append(icon(),miniName,link);if(refreshHadFocus)refresh.focus({preventScroll:true});
 }
 function visible(){return !document.hidden&&["","#overview","#workflow"].includes(location.hash)}
 async function load(force=false){
  if(busy||(!force&&!visible()))return;
  busy=true;const c=new AbortController(),timeout=setTimeout(()=>c.abort(),4000);
  try{const r=await fetch("/api/recovery-u",{cache:"no-store",signal:c.signal});if(!r.ok)throw Error();last=await r.json();loadError=false}
  catch{loadError=true}
  finally{clearTimeout(timeout);busy=false;render()}
 }
 function schedule(){clearTimeout(timer);timer=setTimeout(()=>{load();schedule()},normalizeRecovery(last).summary.active?5000:15000)}
 document.addEventListener("visibilitychange",()=>{if(visible())load()});window.addEventListener("hashchange",()=>{load();schedule()});
 render();load();schedule();
})(typeof window!=="undefined"?window:globalThis);
