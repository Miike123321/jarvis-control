(function(root,factory){const api=factory();if(typeof module==="object"&&module.exports)module.exports=api;else root.JarvisProjectWorkspace=api;})(typeof globalThis!=="undefined"?globalThis:this,function(){
"use strict";
const TABS=[["overview","Обзор"],["requirements","Требования"],["diagrams","Диаграммы"],["roadmap","Roadmap"],["presentations","Презентации"],["communications","Коммуникации"],["decisions","Риски и решения"],["history","История"]];
function tabsFor(pid,features){const add=[];if(features?.checklist===true)add.push(["checklist","Чек-лист"]);if(features?.designs===true)add.push(["designs","Дизайны"]);return [...TABS.slice(0,2),...add,...TABS.slice(2)]}
function isDesignBlock(b){return !!(b&&typeof b.title==="string"&&/макет|дизайн|design/i.test(b.title)&&(Array.isArray(b.slides)&&b.slides.length||Array.isArray(b.links)&&b.links.length))}
function designBlocks(data){const explicit=data?.sections?.designs;if(Array.isArray(explicit)&&explicit.length)return explicit;
 return (Array.isArray(data?.sections?.presentations)?data.sections.presentations:[]).filter(isDesignBlock)}
function bundleForSection(data,pid,section){if(!data||data.features?.designs!==true)return data;
 if(section==="designs")return {...data,sections:{...data.sections,designs:designBlocks(data)}};
 if(section==="presentations")return {...data,sections:{...data.sections,presentations:(Array.isArray(data.sections?.presentations)?data.sections.presentations:[]).filter(b=>!isDesignBlock(b))}};
 return data}

function text(v){return typeof v==="string"?v:String(v??"")}
function safeLink(v){try{if(typeof v!=="string"||/\s/.test(v))return null;const u=new URL(v);return u.protocol==="https:"&&!u.username&&!u.password?u:null}catch{return null}}
function bucket(u){
 if(u.hostname==="miro.com"||u.hostname.endsWith(".miro.com"))return "diagrams";
 if(u.hostname==="trello.com"||u.hostname.endsWith(".trello.com"))return "roadmap";
 if(u.hostname==="docs.google.com"&&u.pathname.startsWith("/presentation/"))return "presentations";
 if(["t.me","telegram.me","fathom.video"].includes(u.hostname))return "communications";
 return "requirements";
}
function model(p={},d={},f={},readAt=""){
 const sections=Object.fromEntries(TABS.map(([id])=>[id,[]]));const seen=new Set();
 function add(label,raw){const u=safeLink(raw);if(!u||seen.has(u.href))return;seen.add(u.href);sections[bucket(u)].push({label:text(label),url:u.href});}
 add("Паспорт проекта",p.passport);
 for(const item of Array.isArray(d.checklist)?d.checklist:[])if(item&&typeof item==="object")add(item.text,item.url);
 const waiting=(Array.isArray(d.waiting)?d.waiting:[]).filter(x=>x&&x.status==="open").map(x=>({id:text(x.id),what:text(x.what),who:text(x.who),since:text(x.since),followup:text(x.followup)}));
 return {id:text(p.id),name:text(p.name),owner:text(p.owner),status:text(p.status),deadline:text(p.deadline),priority:text(p.priority),origin:text(p.origin),next:text(f.task||d.task||p.action),related:text(d.related||p.related),readAt:text(readAt),discussionAt:text(d.updatedAt),sections,waiting};
}
function open(p,d,f,readAt,opts={}){
 let m=model(p,d,f,readAt), current="overview",enriched=null,pendingStoryboardId=null,sbMount=null,activeDiagram=null,checklistMount=null;
 let tabs=tabsFor(m.id,null),pendingTab=null;
 const old=document.getElementById("jarvis-project-workspace");if(old){if(old.open)old.close();old.remove()}
 const dialog=document.createElement("dialog");dialog.id="jarvis-project-workspace";dialog.className="jpw cockpit";dialog.setAttribute("aria-labelledby","cockpit-name");
 const el=(tag,cls,content)=>{const x=document.createElement(tag);if(cls)x.className=cls;if(content!==undefined)x.textContent=text(content);return x};
 const button=(cls,label,fn)=>{const b=el("button",cls,label);b.type="button";b.onclick=fn;return b};
 const header=el("header","jpw-head"), title=el("div","cockpit-title");
 const close=button("jpw-close","← Проекты",()=>dialog.close());
 const name=el("h2","",m.name);name.id="cockpit-name";
 title.append(el("span","jpw-overline","PROJECT / "+m.id),name);
 const status=el("span","cockpit-status",m.status||"Статус не указан");
 const actions=el("div","cockpit-actions");
 const chatToggle=button("jpw-control cockpit-chat-toggle","JARVIS ✦",()=>{dialog.classList.toggle("chat-hidden");chatToggle.setAttribute("aria-expanded",String(!dialog.classList.contains("chat-hidden")));if(!dialog.classList.contains("chat-hidden"))chat.querySelector("textarea")?.focus()});
 chatToggle.setAttribute("aria-expanded","true");
 actions.append(chatToggle);
 if(opts.onConfigure)actions.append(button("jpw-control","Настройки",()=>opts.onConfigure(m.id)));
 header.append(close,title,status,actions);
 const context=el("div","cockpit-context");context.append(el("span","","Данные проекта"),el("span","",m.readAt?"Срез реестра: "+m.readAt.slice(0,10):"Срез не подтверждён"));
 const shell=el("div","cockpit-shell"), rail=el("aside","cockpit-rail"), nav=el("nav","jpw-tabs");nav.setAttribute("aria-label","Разделы проекта");
 const panel=el("section","jpw-panel");panel.setAttribute("aria-label","Материалы проекта");
 const main=el("div","cockpit-main"), toolbar=el("div","cockpit-toolbar"), sectionTitle=el("h3","","Обзор");
 const chat=el("section","pc-root");chat.setAttribute("aria-label","Обсуждение проекта с JARVIS");
 const onChat=()=>{dialog.classList.remove("chat-hidden");chatToggle.setAttribute("aria-expanded","true");chat.querySelector("textarea")?.focus()};
 const discuss=button("jpw-control cockpit-discuss","Обсудить с JARVIS",()=>{onChat();const t=chat.querySelector("textarea");if(t&&!t.value){t.value="По разделу «"+tabs.find(x=>x[0]===current)[1]+"»: ";t.dispatchEvent(new Event("input"));t.setSelectionRange(t.value.length,t.value.length)}});
 toolbar.append(sectionTitle,discuss);main.append(toolbar,panel);
 const icons={overview:"◈",requirements:"≡",diagrams:"◇",roadmap:"↗",presentations:"▣",communications:"✳",decisions:"!",history:"◷",checklist:"✓",designs:"▧"};
 const labels={overview:"Обзор",requirements:"Паспорт и ТЗ",diagrams:"Схемы",roadmap:"Этапы и задачи",presentations:"Презентации",communications:"Связь",decisions:"Риски и решения",history:"История",checklist:"Чек-лист",designs:"Дизайны"};
 function switchTo(id){if(!tabs.some(t=>t[0]===id)){if(!enriched&&["checklist","designs"].includes(id))pendingTab=id;return}pendingTab=null;current=id;render();panel.scrollTop=0}
 function renderNav(){nav.replaceChildren();for(const [id] of tabs){const b=button("jpw-tab","",()=>switchTo(id));b.dataset.tab=id;b.append(el("span","cockpit-icon",icons[id]),el("span","cockpit-nav-label",labels[id]));nav.append(b)}}
 renderNav();
 rail.append(el("div","cockpit-rail-label","РАБОЧЕЕ ПРОСТРАНСТВО"),nav);
 const hint=el("div","cockpit-rail-foot");hint.append(el("span","cockpit-dot"),el("span","","Контекст №"+m.id));rail.append(hint);
 shell.append(rail,main,chat);dialog.append(header,context,shell);
 function controls(){
  const row=el("div","cockpit-inline-actions");
  if(opts.onWait)row.append(button("jpw-control","＋ Ожидаю ответа",()=>opts.onWait(m.id)));
  if(opts.onFocus){const b=button("jpw-control",opts.isFocused?.()?"✓ В фокусе":"В фокус дня",async()=>{b.disabled=true;try{await opts.onFocus(m.id);b.textContent=opts.isFocused?.()?"✓ В фокусе":"В фокус дня";b.setAttribute("aria-pressed",String(!!opts.isFocused?.()))}finally{b.disabled=false}});b.setAttribute("aria-pressed",String(!!opts.isFocused?.()));row.append(b)}
  return row;
 }
 function overview(){
  const summary=el("div","cockpit-summary");
  const next=el("article","cockpit-next");next.append(el("span","cockpit-kicker","СЛЕДУЮЩЕЕ ДЕЙСТВИЕ"),el("strong","",m.next||"Не определено"),controls());
  const blocker=enriched?.sections?.decisions?.[0], decision=button("cockpit-blocker","",()=>switchTo("decisions"));
  decision.append(el("span","cockpit-kicker",blocker?.title||"ОЖИДАНИЯ И РЕШЕНИЯ"),el("strong","",blocker?.body|| (m.waiting.length?m.waiting[0].what:"Открытые блокеры в текущем срезе не указаны")),el("span","cockpit-cta","Риски и решения →"));
  summary.append(next,decision);panel.append(summary);
  const grid=el("div","jpw-grid");
  for(const [k,v] of [["Приёмка",m.owner],["Дедлайн",m.deadline],["Приоритет",m.priority],["Ожидаю ответа",String(m.waiting.length)]]){const item=el("div","jpw-metric");item.append(el("span","jpw-muted",k),el("strong","",v||"Не указано"));grid.append(item)}
  panel.append(grid);
  const shortcuts=el("div","cockpit-shortcuts");
  for(const id of ["requirements",...tabs.filter(t=>["checklist","designs"].includes(t[0])).map(t=>t[0]),"roadmap","diagrams","presentations","communications","history"]){const blocks=bundleForSection(enriched,m.id,id)?.sections?.[id], count=Array.isArray(blocks)?blocks.length:(m.sections[id]||[]).length;const slideCount=(blocks||[]).reduce((a,b)=>a+(b.slides?.length||0),0);const b=button("cockpit-shortcut","",()=>switchTo(id));const taskRows=blocks?.find(x=>/Trello.*чек-лист/i.test(x.title||""))?.rows?.length;
  const detail=slideCount?id==="diagrams"?slideCount+" превью":slideCount+" слайдов":taskRows?taskRows+" пунктов Trello":count?count+(blocks?(count===1?" раздел":" разделов"):(count===1?" ссылка":" ссылок")):"Открыть раздел";
  b.append(el("span","cockpit-shortcut-icon",icons[id]),el("strong","",labels[id]),el("span","jpw-muted",detail),el("span","cockpit-cta","→"));shortcuts.append(b)}
  panel.append(shortcuts);
 }
 function render(){
  const priorScroll=panel.scrollTop;panel.replaceChildren();sectionTitle.textContent=labels[current];
  for(const b of nav.children){const active=b.dataset.tab===current;b.classList.toggle("is-current",active);b.setAttribute("aria-current",active?"page":"false")}
  // Each section keeps the same chat thread; no navigation outside the cockpit is needed.
  if(current==="checklist"){
    if(!window.JarvisProjectChecklist){panel.append(el("p","jpw-muted","Чек-лист пока недоступен."));return}
    if(!checklistMount){checklistMount=el("div","pcl");panel.append(checklistMount);window.JarvisProjectChecklist.mount(checklistMount,m.id)}
    else {panel.append(checklistMount);checklistMount._jarvisChecklistResume?.()}
    panel.scrollTop=priorScroll;
    return
  }
  if(current==="designs"){
    const data=bundleForSection(enriched,m.id,current);
    const has=!!(data&&window.JarvisProjectBundle?.render(panel,current,data));
    if(!has)panel.append(el("p","jpw-muted",enriched?"Подтверждённых макетов пока нет.":"Загружаю проверенные макеты…"));
    panel.scrollTop=priorScroll;
    return
  }

  if(current==="overview")overview();
  if(current==="decisions"){
    const head=el("div","cockpit-wait");head.append(el("h3","","Ожидания · "+m.waiting.length));
    if(opts.onWait)head.append(button("jpw-control","＋ Добавить",()=>opts.onWait(m.id)));
    for(const x of m.waiting){const line=el("div","jpw-item");line.append(el("strong","",x.what),el("span","jpw-muted",[x.who,x.followup&&("Проверить "+x.followup)].filter(Boolean).join(" · ")));
    if(x.id&&opts.onWait){const actions=el("div","cockpit-inline-actions");actions.append(button("jpw-control","Изменить",()=>opts.onWait(m.id,x)));if(opts.onCloseWait){const close=button("jpw-control","Закрыть ожидание",async()=>{close.disabled=true;try{await opts.onCloseWait(m.id,x.id);const state=opts.getCurrent();m=model(p,state.d,state.f,readAt);render()}catch(e){line.append(el("p","jpw-muted",e.message));close.disabled=false}});actions.append(close)}line.append(actions)}head.append(line)}panel.append(head);
  }
  const has=!!(enriched&&window.JarvisProjectBundle&&window.JarvisProjectBundle.render(panel,current,bundleForSection(enriched,m.id,current)));
  if(!has){
   if(current==="overview"){panel.append(el("h3","","Связи"),el("p","",m.related||"Не указаны"))}
   else if(current==="history"){panel.append(el("h3","","Последнее обновление обсуждения"),el("p","",m.discussionAt||"Нет подтверждённой даты"))}
   else if(current!=="decisions"){for(const item of m.sections[current]||[]){const line=el("div","jpw-item"),a=el("a","",item.label+" ↗");a.href=item.url;a.target="_blank";a.rel="noopener noreferrer";line.append(a);panel.append(line)}if(!(m.sections[current]||[]).length)panel.append(el("p","jpw-muted","Подтверждённых материалов пока нет."))}
  }
  if(current==="diagrams"&&activeDiagram&&window.JarvisProjectChat?.renderDiagramArtifact){panel.prepend(window.JarvisProjectChat.renderDiagramArtifact(activeDiagram))}
  if(current==="decisions"&&window.JarvisDecisionCenter?.mountProject){const area=el("div","cockpit-decisions");panel.append(area);window.JarvisDecisionCenter.mountProject(area,m.id)}
  if(current==="presentations"&&window.JarvisStoryboard){const initId=pendingStoryboardId;pendingStoryboardId=null;if(!sbMount){sbMount=el("div","sb-root");panel.append(sbMount);window.JarvisStoryboard.mount(sbMount,m.id,initId?{initialDraftId:initId}:{})}else{panel.append(sbMount);sbMount._jarvisStoryboardResume?.();if(initId)sbMount._jarvisStoryboardOpen?.(initId)}}
  panel.scrollTop=priorScroll;
 }
 dialog.cockpitAbort=new AbortController();
 for(const id of ["project-editor","waiting-editor"]){const e=document.getElementById(id);if(e)e.addEventListener("close",()=>{if(!dialog.isConnected||!opts.getCurrent)return;const state=opts.getCurrent();m=model(p,state.d,state.f,readAt);render()},{signal:dialog.cockpitAbort.signal})}
 document.body.append(dialog);dialog.addEventListener("close",()=>{dialog.cockpitAbort?.abort();dialog.remove()},{once:true});
 function openStoryboardDraft(id){if(!id)return;if(current==="presentations"&&sbMount&&typeof sbMount._jarvisStoryboardOpen==="function"){sbMount._jarvisStoryboardOpen(id);return}pendingStoryboardId=id;switchTo("presentations")}
 render();dialog.showModal();if(window.JarvisProjectChat)window.JarvisProjectChat.mount(chat,m.id,{onOpenStoryboard:openStoryboardDraft,onOpenTab:id=>switchTo(id),onOpenDiagram:art=>{activeDiagram=art;switchTo("diagrams")}});
 if(window.JarvisProjectBundle)window.JarvisProjectBundle.load(m.id).then(data=>{if(data&&dialog.isConnected){enriched=data;tabs=tabsFor(m.id,data.features);renderNav();if(pendingTab&&tabs.some(t=>t[0]===pendingTab))switchTo(pendingTab);else render()}});
 return dialog;
}
return {model,safeLink,open,TABS,tabsFor,designBlocks,bundleForSection};
});
