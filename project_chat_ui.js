"use strict";
(() => {
 function el(tag,cls,text){const x=document.createElement(tag);if(cls)x.className=cls;if(text!==undefined)x.textContent=String(text);return x}
 const drafts=new Map(),modePref=new Map();
 const NODE_LABELS={start:"Старт",end:"Финиш",action:"Действие",decision:"Условие",actor:"Участник",system:"Система",data:"Данные",note:"Заметка"};
 function revLabel(art){
  const r=Number(art.revision)||1;
  const p=Number(art.previous_revision);
  return p?"ред. "+r+" (была "+p+")":"ред. "+r;
 }
 function renderStoryboardArtifact(art,opts){
  const box=el("div","pc-artifact pc-artifact-storyboard");
  box.setAttribute("role","region");
  box.setAttribute("aria-label","Локальный черновик презентации: "+(art.title||"без названия"));
  const head=el("div","pc-artifact-head");
  head.append(el("span","pc-artifact-badge","Локальный черновик · не опубликовано"));
  head.append(el("span","pc-artifact-meta","Презентация · "+revLabel(art)+" · "+(art.slide_count||0)+" сл."));
  box.append(head,el("strong","pc-artifact-title",art.title||"Черновик презентации"));
  const slides=Array.isArray(art.slides)?art.slides:(Array.isArray(art.titles)?art.titles.map(t=>({title:t})):[]);
  if(slides.length){
   const list=el("ol","pc-slide-list");
   slides.slice(0,20).forEach(s=>{
    const li=el("li","pc-slide-item");
    li.append(el("span","pc-slide-title",s.title||"Без заголовка"));
    const snippet=s.content||s.visual||"";
    if(snippet)li.append(el("span","pc-slide-snippet",snippet));
    list.append(li);
   });
   box.append(list);
  }
  if(art.id&&typeof opts.onOpenStoryboard==="function"){
   const btn=el("button","pc-open-draft","Открыть черновик");
   btn.type="button";
   btn.setAttribute("aria-label","Открыть черновик презентации "+(art.title||""));
   btn.addEventListener("click",()=>opts.onOpenStoryboard(art.id));
   box.append(btn);
  }
  return box;
 }
 let graphSeq=0;
 function graphPreview(nodes,edges,title){
  const ns="http://www.w3.org/2000/svg",make=(tag,attrs={},txt)=>{const e=document.createElementNS(ns,tag);for(const [k,v] of Object.entries(attrs))e.setAttribute(k,String(v));if(txt!==undefined)e.textContent=String(txt);return e};
  const w=330,step=82,h=nodes.length*step+32,arrow="pc-arrow-"+(++graphSeq);
  const svg=make("svg",{viewBox:"0 0 "+w+" "+h,role:"img","aria-label":title+" — схема связей",class:"pc-graph"});
  svg.append(make("title",{},title));
  const defs=make("defs"),marker=make("marker",{id:arrow,viewBox:"0 0 8 8",refX:7,refY:4,markerWidth:7,markerHeight:7,orient:"auto-start-reverse"});marker.append(make("path",{d:"M0 0L8 4L0 8Z",fill:"#71dce9"}));defs.append(marker);svg.append(defs);
  const pos=new Map(nodes.map((n,i)=>[n.id,{x:46,y:18+i*step,idx:i}]));
  for(const [i,e] of edges.entries()){
   const a=pos.get(e.from),b=pos.get(e.to);if(!a||!b)continue;
   let d;if(b.idx===a.idx+1)d="M156 "+(a.y+50)+"V"+b.y;
   else {const lane=278+(i%4)*12;d="M266 "+(a.y+25)+"H"+lane+"V"+(b.y+25)+"H266"}
   const line=make("path",{d,fill:"none",stroke:"#71dce9","stroke-width":1.5,"marker-end":"url(#"+arrow+")","stroke-dasharray":b.idx<=a.idx?"4 3":"none"});line.append(make("title",{},(e.label||"")+" "+e.from+" → "+e.to));svg.append(line);
  }
  for(const n of nodes){
   const q=pos.get(n.id),g=make("g"),label=String(n.label||n.id||"");g.append(make("rect",{x:q.x,y:q.y,width:220,height:50,rx:n.kind==="start"||n.kind==="end"?24:8,fill:"#132733",stroke:n.kind==="decision"?"#e6bd6b":"#437a8a","stroke-width":1.4}));
   g.append(make("title",{},label+" · "+(NODE_LABELS[n.kind]||n.kind)));
   g.append(make("text",{x:q.x+110,y:q.y+17,"text-anchor":"middle",fill:"#8ecad3","font-size":10},NODE_LABELS[n.kind]||n.kind));
   g.append(make("text",{x:q.x+110,y:q.y+35,"text-anchor":"middle",fill:"#edf7fb","font-size":12},label.length>31?label.slice(0,29)+"…":label));svg.append(g);
  }
  const frame=el("div","pc-graph-frame");frame.append(svg);return frame;
 }
 function renderDiagramArtifact(art,opts={}){
  const g=art.graph&&typeof art.graph==="object"?art.graph:{};
  const nodes=Array.isArray(g.nodes)?g.nodes:[];
  const edges=Array.isArray(g.edges)?g.edges:[];
  const title=art.title||g.title||"Черновик схемы";
  const kind=art.diagram_kind||g.kind||"custom";
  const box=el("div","pc-artifact pc-artifact-diagram");
  box.setAttribute("role","region");
  box.setAttribute("aria-label","Локальный черновик схемы: "+title);
  const head=el("div","pc-artifact-head");
  head.append(el("span","pc-artifact-badge","Локальный черновик · не опубликовано"));
  head.append(el("span","pc-artifact-meta","Схема ("+kind+") · "+revLabel(art)));
  box.append(head,el("strong","pc-artifact-title",title));
  if(nodes.length)box.append(graphPreview(nodes,edges,title));
  const nodeMap=new Map();
  if(nodes.length){
   const sec=el("div","pc-dg-section");
   sec.append(el("span","pc-label","Узлы ("+nodes.length+")"));
   const list=el("ul","pc-node-list");
   nodes.slice(0,25).forEach(n=>{
    const label=n.label||n.id||"";
    nodeMap.set(n.id,label);
    const li=el("li","pc-node");
    li.append(el("span","pc-node-kind",NODE_LABELS[n.kind]||n.kind||"узел"));
    li.append(el("span","pc-node-label",label));
    list.append(li);
   });
   sec.append(list);
   box.append(sec);
  }
  if(edges.length){
   const sec=el("div","pc-dg-section");
   sec.append(el("span","pc-label","Связи ("+edges.length+")"));
   const list=el("ul","pc-edge-list");
   edges.slice(0,50).forEach(e=>{
    const from=nodeMap.get(e.from)||e.from||"?";
    const to=nodeMap.get(e.to)||e.to||"?";
    const text=e.label?from+" —["+e.label+"]→ "+to:from+" → "+to;
    list.append(el("li","pc-edge",text));
   });
   sec.append(list);
   box.append(sec);
  }
  if(art.id&&typeof opts.onOpenDiagram==="function"){const btn=el("button","pc-open-draft","Открыть схему");btn.type="button";btn.addEventListener("click",()=>opts.onOpenDiagram(art));box.append(btn)}
  return box;
 }
 function renderArtifact(art,opts){
  if(!art||typeof art!=="object")return null;
  if(art.kind==="storyboard")return renderStoryboardArtifact(art,opts);
  if(art.kind==="diagram")return renderDiagramArtifact(art,opts);
  return null;
 }
 function mount(target,projectId,opts={}){
  let items=[],offlineDrafts=[],poll=null,pending=false,requestId=null,lastMessage='',mode=modePref.get(projectId)||(navigator.onLine?"auto":"offline"),modelReady=true,snapshot={};
  const title=el("div","pc-head");title.append(el("span","pc-avatar","✦"),el("div","pc-heading"));title.lastChild.append(el("strong","","J.A.R.V.I.S."),el("span","pc-muted","Ассистент проекта №"+projectId));
  const chooser=el("div","pc-mode");const auto=el("button","secondary","AUTO · Экономный"),online=el("button","secondary","JARVIS · Online"),offline=el("button","secondary","Пятница · Offline");online.type=offline.type=auto.type="button";chooser.append(auto,online,offline);
  auto.title="AUTO: сложные задачи онлайн могут учитывать только предыдущие ответы AUTO. Явные офлайн-черновики остаются на Mac до отправки.";const sourceButton=el("button","secondary","Обновить Drive / Miro");sourceButton.type="button";const passportButton=el("button","secondary","Паспорт · прочитать напрямую");passportButton.type="button";const passportPane=el("details","pc-local-passport");passportPane.hidden=true;const offlineInfo=el("p","pc-offline-info");const draftPanel=el("div","pc-offline-drafts");draftPanel.hidden=true;
  const transcript=el("div","pc-log");transcript.setAttribute("aria-live","polite");
  const form=el("form","pc-form");const input=el("textarea","");input.placeholder="Напишите вопрос или что изменить в этом проекте…";input.rows=4;input.value=drafts.get(projectId)||"";input.addEventListener("input",()=>drafts.set(projectId,input.value));input.maxLength=4000;input.setAttribute("aria-label","Сообщение по проекту");const send=el("button","pc-send","Отправить");send.type="submit";const note=el("p","pc-note","⌘ ↵ отправить · Локальные черновики без внешней публикации.");const error=el("p","pc-error");form.append(input,send);const sources=el("div","pc-mode");sources.append(sourceButton,passportButton);target.append(title,chooser,sources,passportPane,offlineInfo,transcript,draftPanel,form,note,error);
  passportButton.onclick=async()=>{if(mode==="offline")return;passportButton.disabled=true;try{const r=await fetch("/api/project-local-source",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({project_id:projectId})});const d=await r.json();if(!r.ok)throw Error(d.error||"Паспорт недоступен");passportPane.replaceChildren(el("summary","","Прочитан паспорт из Google Docs"),el("p","pc-muted","Только локальное отображение. Не отправлено в модели; внешние документы не изменены."));const content=el("pre","",d.text||"");passportPane.append(content);passportPane.hidden=false;passportPane.open=true}catch(e){error.textContent=e.message}finally{passportButton.disabled=false}};
  async function call(data,route=mode){const endpoint=route==="offline"?"/api/friday-offline":"/api/project-chat";const r=await fetch(endpoint+(!data?"?project_id="+encodeURIComponent(projectId)+(route==="auto"?"&mode=auto":""):""),data?{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(data),credentials:"same-origin"}:{cache:"no-store"});let x;try{x=await r.json()}catch{throw Error("Обсуждение недоступно")}if(!r.ok)throw Error(x.error||"Не удалось");return x}
  function updateMode(){title.querySelector(".pc-avatar")?.classList.toggle("is-friday",mode==="offline");auto.setAttribute("aria-pressed",String(mode==="auto"));online.setAttribute("aria-pressed",String(mode==="online"));offline.setAttribute("aria-pressed",String(mode==="offline"));auto.disabled=online.disabled=offline.disabled=pending;title.querySelector("strong").textContent=mode==="offline"?"Пятница":mode==="auto"?"J.A.R.V.I.S. AUTO":"J.A.R.V.I.S.";offlineInfo.hidden=mode!=="offline";sourceButton.hidden=mode==="offline";passportButton.hidden=mode==="offline";sourceButton.disabled=pending||items.some(m=>m.cloud_pending&&m.body.includes("Обнови карточку"));offlineInfo.textContent=mode==="offline"?(modelReady?"Локальная Qwen · без сети и подписок. ":"Локальная модель не установлена. ")+(snapshot.registry_read_at?"Срез: "+String(snapshot.registry_read_at).slice(0,10)+". ":"")+(snapshot.bundle_verified_at?"Материалы: "+String(snapshot.bundle_verified_at).slice(0,10):"Полный пакет материалов не закеширован."):"";note.textContent=mode==="auto"?"AUTO: поля из реестра → без модели, простой вопрос → Qwen, сложный → Codex.":mode==="offline"?"⌘ ↵ отправить · Черновики только локально, без публикации и без расхода подписок.":"⌘ ↵ отправить · Локальные черновики без внешней публикации."}
  function selectMode(next){if(pending||mode===next)return;mode=next;modePref.set(projectId,mode);items=[];offlineDrafts=[];requestId=null;lastMessage="";if(poll)clearTimeout(poll);render();refresh()}
  auto.onclick=()=>selectMode("auto");online.onclick=()=>selectMode("online");offline.onclick=()=>selectMode("offline");
  sourceButton.onclick=async()=>{if(mode==="offline"||sourceButton.disabled)return;sourceButton.disabled=true;try{await call({project_id:projectId,request_id:crypto.randomUUID(),message:"Обнови карточку проекта из Drive и Miro"},"online");await refresh()}catch(e){error.textContent=e.message;sourceButton.disabled=false}};
  const kinds={note:"Заметка",task:"Задача",decision:"Решение",document:"Документ"};
  function draftEditor(message,old){const box=el("div","pc-offline-editor");const h=el("strong","",old?"Редактировать черновик":"Сохранить локальный черновик");const type=el("select");if(old)type.disabled=true;for(const [k,v] of Object.entries(kinds)){const o=el("option","",v);o.value=k;type.append(o)}if(old)type.value=old.kind;
   const name=el("input");name.maxLength=160;name.value=old?.title||message.body.slice(0,120);const body=el("textarea");body.rows=5;body.maxLength=6000;body.value=old?.body||message.answer;const status=el("span","pc-muted");const save=el("button","secondary",old?"Сохранить редакцию":"Сохранить"),review=el("button","secondary","Передать на проверку");save.type=review.type="button";
   async function apply(action){save.disabled=review.disabled=true;try{const base={project_id:projectId,title:name.value,body:body.value};if(old)await call({...base,action,id:old.id,revision:old.revision},"offline");else{const r=await call({...base,action:"save",message_id:message.id,kind:type.value},"offline");if(action==="review")await call({...base,action:"review",id:r.id,revision:r.revision},"offline")}box.remove();await refresh()}catch(e){status.textContent=e.message;save.disabled=review.disabled=false}}
   save.onclick=()=>apply("edit");review.onclick=()=>apply("review");box.append(h,type,name,body,save,review,status);return box}
  function renderDrafts(){draftPanel.hidden=mode!=="offline"&&!(mode==="auto"&&offlineDrafts.length);draftPanel.replaceChildren();if(mode!=="offline"&&mode!=="auto")return;const details=el("details","pc-draft-summary");details.open=offlineDrafts.length>0;details.append(el("summary","","Офлайн-черновики · "+offlineDrafts.length));
   for(const d of offlineDrafts){const row=el("div","jpw-item");row.append(el("strong","",kinds[d.kind]+" · "+d.title),el("span","pc-muted",d.state==="needs_review"?(({passed:"Проверен Codex/Gemini",blocked:"Контроль остановил · новая редакция",queued:"В очереди онлайн",running:"Проверка онлайн",not_sent:"Ожидает отправки онлайн"}[d.review_status]||"Ожидает отправки онлайн")+" · ред. "+d.revision):"Локальный черновик · ред. "+d.revision));const edit=el("button","secondary","Открыть");edit.type="button";edit.onclick=()=>{if(!row.querySelector(".pc-offline-editor"))row.append(draftEditor(null,d))};row.append(edit);if(d.state==="needs_review"&&(!d.review_status||d.review_status==="not_sent")){const handoff=el("button","secondary","Отправить Codex + Gemini");handoff.type="button";handoff.title="Только эта редакция передаётся онлайн. Другие офлайн-черновики остаются на Mac.";handoff.onclick=async()=>{if(pending)return;handoff.disabled=true;try{await call({project_id:projectId,request_id:crypto.randomUUID(),mode:"online",message:"Подготовь проверенный документ по черновику Пятницы.",friday_draft:{id:d.id,revision:d.revision}},"online");selectMode("auto");await refresh()}catch(e){error.textContent=e.message;handoff.disabled=false}};row.append(handoff)}details.append(row)}draftPanel.append(details)}

  function render(){
   transcript.replaceChildren();
   if(!items.length)transcript.append(el("p","pc-muted",mode==="offline"?"Обсудите проект с Пятницей без интернета. Черновики останутся на Mac.":"Задайте вопрос JARVIS или попросите создать локальный черновик презентации или схемы."));
   for(const m of items){const user=el("div","pc-message pc-user");user.append(el("span","pc-label","Вы"),el("p","",m.body));transcript.append(user);
    if(m.answer||m.artifact){
     const a=el("div","pc-message pc-assistant");
     a.append(el("span","pc-label",m.status==="blocked"?"Требует внимания":m.quality?.status==="local_source"?"Реестр · локально":m.quality?.status==="offline_unreviewed"?"Пятница · локально":"J.A.R.V.I.S."));
     if(m.answer)a.append(el("p","",m.answer));
     if(m.cloud_status){const label=({queued:"Dot · в очереди",running:"Dot · проверяет источники",done:"Dot · обработано",blocked:"Dot · требуется внимание",uncertain:"Dot · результат не подтверждён"})[m.cloud_status]||m.cloud_status;a.append(el("span","pc-quality",label))}
     if(m.quality){const q=m.quality;const status={passed:"Контроль пройден",blocked:"Контроль остановил",needs_owner:"Нужны сведения владельца",unavailable:"Контроль недоступен",reviewing:"Проверка",repairing:"Исправление",offline_unreviewed:"Черновик · без независимой проверки",local_source:"Без модели · сохранённый срез"};const badge=el("span","pc-quality "+q.status,status[q.status]||q.status);a.append(badge);if(q.reviewer)a.append(el("span","pc-muted"," "+q.author+" → "+q.reviewer+" · проход "+(q.attempts||1)))}

     if(m.quality?.status==="offline_unreviewed"&&m.status==="done"){const b=el("button","secondary","Сохранить черновик");b.type="button";b.onclick=()=>{if(!a.querySelector(".pc-offline-editor"))a.append(draftEditor(m,null))};a.append(b)}
     if(m.quality?.status==="passed"&&m.status==="done"&&(!m.artifact||m.artifact.kind==="diagram")){
      const external=el("button","secondary",m.artifact?.kind==="diagram"?"Создать копию в Miro":"Добавить в паспорт");external.type="button";
      external.onclick=async()=>{if(a.querySelector(".pc-offline-editor"))return;external.disabled=true;const box=el("div","pc-offline-editor");a.append(box);try{
       const r=await fetch("/api/project-change?project_id="+encodeURIComponent(projectId),{cache:"no-store"});const x=await r.json();if(!r.ok)throw Error(x.error||"Источники недоступны");
       const diagram=m.artifact?.kind==="diagram",target=el("select"),section=el("input");section.placeholder="Название существующего раздела паспорта";section.maxLength=160;
       if(diagram){if(!x.boards?.length)throw Error("В срезе нет подтверждённой доски Miro");for(const v of x.boards){const o=el("option","",v.label);o.value=v.url;target.append(o)}box.append(el("p","pc-muted","Будет создана новая копия схемы, исходник не изменится."))}
       else{if(!x.passport)throw Error("Паспорт проекта не подтверждён");const o=el("option","","Паспорт проекта");o.value=x.passport;target.append(o);box.append(section,el("p","pc-muted","Добавляется именно проверенный текст выше, без перезаписи существующих требований."))}
       const go=el("button","primary","Подтвердить передачу Dot");go.type="button";go.onclick=async()=>{if(!diagram&&!section.value.trim()){error.textContent="Укажи точное название раздела.";return}if(!confirm(diagram?"Создать новую копию именно этой проверенной схемы в выбранной доске?":"Добавить именно этот проверенный текст в указанный раздел паспорта?"))return;go.disabled=true;try{const res=await fetch("/api/project-change",{method:"POST",headers:{"Content-Type":"application/json"},credentials:"same-origin",body:JSON.stringify({project_id:projectId,message_id:m.id,kind:diagram?"create_miro_diagram":"append_passport",target:target.value,section:section.value})});const data=await res.json();if(!res.ok)throw Error(data.error);box.remove();await refresh()}catch(e){error.textContent=e.message;go.disabled=false}};box.append(target,go)
      }catch(e){box.append(el("p","pc-error",e.message));external.disabled=false}};a.append(external)
     }
     const preview=renderArtifact(m.artifact,opts);
     if(preview)a.append(preview);
     transcript.append(a);
    }
    else if(m.status==="queued"||m.status==="running")transcript.append(el("p","pc-muted",m.quality?.status==="reviewing"?"Независимая проверка результата…":m.quality?.status==="repairing"?"Исправление замечаний…":m.status==="running"?"JARVIS разбирает вопрос…":"В очереди…"))
   }
   pending=items.some(m=>m.status==="queued"||m.status==="running");send.disabled=pending||mode==="offline"&&!modelReady;send.textContent=pending?"Обработка…":"Отправить";transcript.scrollTop=transcript.scrollHeight;updateMode();renderDrafts();
  }
  async function refresh(){if(!target.isConnected){if(poll)clearTimeout(poll);return}const route=mode;try{const x=await call(null,route);if(route!==mode)return;items=Array.isArray(x.messages)?x.messages:[];if(mode==="offline"||mode==="auto"){offlineDrafts=x.drafts||[];modelReady=x.model_ready;snapshot=x.snapshot||{}}render();error.textContent=""}catch(e){error.textContent=e.message}finally{if(target.isConnected&&(pending||items.some(m=>m.cloud_pending))&&route===mode)poll=setTimeout(refresh,pending?2000:10000)}}
  form.addEventListener("submit",async e=>{e.preventDefault();if(pending||!input.value.trim())return;const value=input.value;send.disabled=true;pending=true;updateMode();
   try{if(!requestId||lastMessage!==value){requestId=(globalThis.crypto?.randomUUID?.()||("msg-"+Date.now()+"-"+Math.random().toString(36).slice(2)));lastMessage=value;}const result=await call({project_id:projectId,request_id:requestId,message:value,...(mode==="offline"?{action:"send"}:{mode})});if(result.open_tab&&typeof opts.onOpenTab==="function")opts.onOpenTab(result.open_tab);requestId=null;lastMessage='';if(input.value===value){input.value="";drafts.delete(projectId)}else drafts.set(projectId,input.value);error.textContent="";await refresh()}catch(e){pending=false;send.disabled=false;updateMode();error.textContent=e.message}
  });
  input.addEventListener("keydown",e=>{if(e.key==="Enter"&&(e.metaKey||e.ctrlKey)){e.preventDefault();form.requestSubmit()}});
  // Mount is appended before the dialog is inserted; schedule the initial fetch.
  setTimeout(refresh,0);
 }
 window.JarvisProjectChat={mount,renderDiagramArtifact};
})();
