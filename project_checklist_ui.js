"use strict";
(()=>{
 const TZ={todo:"Не начато",writing:"Пишется",review:"На согласовании",approved:"Согласовано"};
 const IMPL={todo:"Не начато",in_progress:"В работе",blocked:"Заблокировано",done:"Реализовано"};
 const FIELDS=["text","group","owner_comment","acceptance","assignee","source","tz_status","implementation_status"];
 const el=(t,c,v)=>{const x=document.createElement(t);if(c)x.className=c;if(v!==undefined)x.textContent=String(v);return x};
 const button=(v,fn,cl="pcl-button")=>{const b=el("button",cl,v);b.type="button";b.addEventListener("click",fn);return b};
 function mount(root,pid){
  if(!root||typeof pid!=="string"||!(/^[A-Za-z0-9_-]{1,80}$/).test(pid)||root.dataset.checklistMounted==="true")return;
  root.dataset.checklistMounted="true";
  root.classList.add("pcl");
  const heading=el("div","pcl-header"),title=el("h3","","Рабочий чек-лист"),summary=el("span","pcl-summary","Загрузка…");
  heading.append(title,summary);
  const note=el("p","pcl-note","Здесь фиксируются согласованные пункты проекта. Изменения остаются в JARVIS на этом Mac; внешние ТЗ и Trello автоматически не меняются.");
  const add=el("form","pcl-add"), addText=el("input","pcl-input"), addGroup=el("input","pcl-input");
  addText.type=addGroup.type="text";addText.placeholder="Новый пункт чек-листа";addText.required=true;addText.maxLength=1200;addText.setAttribute("aria-label","Новый пункт");
  addGroup.placeholder="Раздел (необязательно)";addGroup.maxLength=160;addGroup.setAttribute("aria-label","Раздел нового пункта");
  const addBtn=el("button","pcl-button pcl-primary","＋ Добавить");addBtn.type="submit";add.append(addText,addGroup,addBtn);
  const status=el("p","pcl-status");status.setAttribute("role","status");
  const reload=button("Обновить",()=>load(false),"pcl-button");
  const controls=el("div","pcl-controls"), filter=el("select","pcl-input");
  for(const [v,n] of [["all","Все активные пункты"],["open","Только не реализованные"],["done","Реализованные"],["tz","ТЗ не согласовано"]]){const o=el("option","",n);o.value=v;filter.append(o)}
  filter.setAttribute("aria-label","Фильтр чек-листа");controls.append(filter,reload);
  const list=el("div","pcl-list"),archive=el("details","pcl-archive"),archiveTitle=el("summary","","Архив"),archiveList=el("div","pcl-list");
  archive.append(archiveTitle,archiveList);root.append(heading,note,controls,add,status,list,archive);
  let state=null, busy=false, conflict=false, selectedFilter="all";
  const drafts=new Map(),dirty=new Set(),dirtyFields=new Map(),mergeConflict=new Map();
  function msg(text,kind=""){status.textContent=text;status.dataset.kind=kind}
  function setBusy(v){busy=v;addBtn.disabled=v||conflict||!state;reload.disabled=v;filter.disabled=v||conflict;for(const b of root.querySelectorAll(".pcl-row button,.pcl-row input,.pcl-row textarea,.pcl-row select"))b.disabled=v||conflict||b.dataset.fixed==="true";}
  function ensureModel(item){
   if(!drafts.has(item.id)){const d={};for(const f of FIELDS)d[f]=item[f]||"";drafts.set(item.id,d)}
   return drafts.get(item.id)
  }
  function sync(next){
   if(!next||next.project_id!==pid||!Number.isInteger(next.revision)||!Array.isArray(next.items))throw new Error("Неверный ответ локального хранилища.");
   const ids=new Set(next.items.map(x=>x.id));for(const id of drafts.keys())if(!ids.has(id)){drafts.delete(id);dirty.delete(id);dirtyFields.delete(id);mergeConflict.delete(id)}
   const prev=new Map((state?.items||[]).map(x=>[x.id,x]));
   for(const item of next.items){
    if(!dirty.has(item.id)){drafts.delete(item.id);ensureModel(item);continue}
    const d=ensureModel(item), changed=dirtyFields.get(item.id)||new Set(),before=prev.get(item.id), collisions=mergeConflict.get(item.id)||new Set();
    for(const f of FIELDS){if(!changed.has(f))d[f]=item[f]||"";else if(before&&before[f]!==item[f])collisions.add(f);}
    if(collisions.size)mergeConflict.set(item.id,collisions)
   }
   state=next;
  }
  async function load(auto){
   if(busy||((dirty.size||conflict)&&auto))return;
   setBusy(true);
   try{const r=await fetch("/api/project-checklist?project_id="+encodeURIComponent(pid),{cache:"no-store"});if(!r.ok)throw new Error("Чек-лист недоступен.");
    sync(await r.json());conflict=false;render();msg(dirty.size?"Редакция обновлена; ваши черновики сохранены в форме. Сверьте их с новыми данными перед сохранением.":"Данные получены из локального хранилища.");
   }catch(e){msg(e.message,"error")}
   finally{setBusy(false)}
  }
  async function request(action,extra,after){
   if(busy||conflict||!state)return;
   setBusy(true);msg("Сохраняю…");
   try{
    const r=await fetch("/api/project-checklist",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({project_id:pid,revision:state.revision,action,...extra})});
    if(r.status===409){conflict=true;msg("Конфликт редакций. Черновики не потеряны. Нажмите «Обновить», сверьте их и повторите сохранение вручную.","error");return;}
    if(!r.ok){let x;try{x=await r.json()}catch{}throw new Error(x?.error||"Не удалось сохранить пункт.")}
    const next=await r.json();sync(next);if(after)after();render();msg("Сохранено на Mac · ред. "+state.revision,"success");
   }catch(e){msg(e.message,"error")}
   finally{setBusy(false)}
  }
  function field(label,control){const f=el("label","pcl-field");f.append(el("span","pcl-label",label),control);return f}
  function input(d,name,placeholder,max,multi=false){
   const c=el(multi?"textarea":"input","pcl-input");if(!multi)c.type="text";else c.rows=name==="text"?2:2;
   c.value=d[name];c.maxLength=max;c.placeholder=placeholder;return c
  }
  function select(dict,value){const s=el("select","pcl-input");for(const [v,n] of Object.entries(dict)){const o=el("option","",n);o.value=v;s.append(o)}s.value=value;return s}
  function card(item,idx,active){
   const d=ensureModel(item),box=el("article","pcl-row");box.dataset.status=d.implementation_status;
   const top=el("div","pcl-row-top"),number=el("span","pcl-num",String(idx+1).padStart(2,"0")),dirtyLabel=el("span","pcl-dirty",dirty.has(item.id)?"Не сохранено":"");
   top.append(number,el("span","pcl-row-label",item.group||"Пункт"),dirtyLabel);
   const textArea=input(d,"text","Что должно быть сделано",1200,true),group=input(d,"group","Раздел или этап",160),comment=input(d,"owner_comment","Комментарий владельца",2000,true),
     acceptance=input(d,"acceptance","Что должно быть принято",2000,true),assignee=input(d,"assignee","Ответственный",150),source=input(d,"source","Документ, ссылка или основание",1200,true);
   textArea.required=true;const tz=select(TZ,d.tz_status),impl=select(IMPL,d.implementation_status),check=el("input","pcl-check");check.type="checkbox";check.checked=d.implementation_status==="done";
   const badge=el("label","pcl-check-label");badge.append(check,el("span","","Реализовано"));
   const tags=el("div","pcl-fields pcl-statuses");tags.append(field("Статус ТЗ",tz),field("Статус реализации",impl),badge);
   const fields=el("div","pcl-fields");fields.append(field("Раздел",group),field("Ответственный",assignee),field("Комментарий владельца",comment),field("Критерий приёмки",acceptance),field("Источник / основание",source));
   const actions=el("div","pcl-actions");const save=button("Сохранить пункт",()=>saveRow(),"pcl-button pcl-primary");
   function mark(f){dirty.add(item.id);if(!dirtyFields.has(item.id))dirtyFields.set(item.id,new Set());dirtyFields.get(item.id).add(f);dirtyLabel.textContent="Не сохранено";save.dataset.fixed="false";save.disabled=busy||conflict;box.dataset.status=d.implementation_status}
   function discard(){dirty.delete(item.id);dirtyFields.delete(item.id);drafts.delete(item.id);mergeConflict.delete(item.id);render();msg("Локальный черновик этого пункта отменён.")}
   const coll=mergeConflict.get(item.id);
   if(coll?.size){const conflictBox=el("p","pcl-status","Редакция изменена. Сохранённые значения затронутых полей: "+[...coll].map(f=>f+": "+String(item[f]||"—")).join(" · "));conflictBox.dataset.kind="error";box.append(conflictBox)}
   function saveRow(){
    if(!d.text.trim()){msg("Введите текст пункта.","error");textArea.focus();return}
    const selected=dirtyFields.get(item.id)||new Set();if(!selected.size)return;
    request("update",{id:item.id,fields:Object.fromEntries([...selected].map(f=>[f,d[f]]))},()=>{dirty.delete(item.id);dirtyFields.delete(item.id);drafts.delete(item.id);mergeConflict.delete(item.id)})
   }
   for(const [key,c] of [["text",textArea],["group",group],["owner_comment",comment],["acceptance",acceptance],["assignee",assignee],["source",source]])
     c.addEventListener("input",()=>{d[key]=c.value;mark(key)});
   tz.addEventListener("change",()=>{d.tz_status=tz.value;mark("tz_status");saveRow()});
   impl.addEventListener("change",()=>{d.implementation_status=impl.value;check.checked=impl.value==="done";mark("implementation_status");saveRow()});
   check.addEventListener("change",()=>{d.implementation_status=check.checked?"done":"todo";impl.value=d.implementation_status;mark("implementation_status");saveRow()});
   if(item.archived){
    const restore=button("Восстановить",()=>request("restore",{id:item.id}));
    actions.append(restore);
    for(const c of [textArea,group,comment,acceptance,assignee,source,tz,impl,check]){c.disabled=true;c.dataset.fixed="true"}
   }else{
    const pos=active.findIndex(i=>i.id===item.id);
    const up=button("↑",()=>request("move",{id:item.id,direction:-1})),down=button("↓",()=>request("move",{id:item.id,direction:1}));
    up.setAttribute("aria-label","Переместить пункт выше");down.setAttribute("aria-label","Переместить пункт ниже");
    if(pos<=0){up.disabled=true;up.dataset.fixed="true"}if(pos>=active.length-1){down.disabled=true;down.dataset.fixed="true"}
    const arc=button("В архив",()=>{if(dirty.has(item.id)){msg("Сначала сохраните изменения пункта перед архивированием.","error");return}request("archive",{id:item.id})});
    actions.append(save,button("Отменить правки",discard),up,down,arc);
    if(!dirty.has(item.id)){save.disabled=true;save.dataset.fixed="true";save.addEventListener("focus",()=>{ /* native focus when edited */ });}
    // mark() clears this one only; never enable unavailable reorder controls.
    for(const c of [textArea,group,comment,acceptance,assignee,source,tz,impl,check])c.addEventListener("input",()=>{save.dataset.fixed="false";save.disabled=busy||conflict});
    tz.addEventListener("change",()=>{save.dataset.fixed="false"});impl.addEventListener("change",()=>{save.dataset.fixed="false"});check.addEventListener("change",()=>{save.dataset.fixed="false"});
   }
   box.append(top,field("Функционал / требование",textArea),tags,fields,actions);return box
  }
  function render(){
   if(!state)return;const active=state.items.filter(x=>!x.archived),archived=state.items.filter(x=>x.archived);
   const done=active.filter(x=>x.implementation_status==="done").length, tz=active.filter(x=>x.tz_status==="approved").length;
   summary.textContent="Реализовано "+done+"/"+active.length+" · ТЗ согласовано "+tz+"/"+active.length+" · ред. "+state.revision;
   list.replaceChildren();archiveList.replaceChildren();archiveTitle.textContent="Архив · "+archived.length;
   const shown=active.filter(x=>dirty.has(x.id)||selectedFilter==="all"||(selectedFilter==="open"&&x.implementation_status!=="done")||(selectedFilter==="done"&&x.implementation_status==="done")||(selectedFilter==="tz"&&x.tz_status!=="approved"));
   let last=null;for(const x of shown){const g=x.group||"Без раздела";if(g!==last){list.append(el("h4","pcl-group",g));last=g}list.append(card(x,active.findIndex(i=>i.id===x.id),active))}
   if(!shown.length)list.append(el("p","pcl-note",active.length?"Нет пунктов по выбранному фильтру.":"Чек-лист пока пуст. Добавьте пункт или внесите согласованные требования."));
   for(const [i,x] of archived.entries())archiveList.append(card(x,i,active));
   if(!archived.length)archiveList.append(el("p","pcl-note","Архив пуст."));
  }
  add.addEventListener("submit",e=>{e.preventDefault();if(!addText.value.trim())return;
   request("add",{fields:{text:addText.value,group:addGroup.value}},()=>{addText.value="";addGroup.value=""})});
  filter.addEventListener("change",()=>{selectedFilter=filter.value;render()});
  root._jarvisChecklistResume=()=>load(true);
  load(false);
 }
 window.JarvisProjectChecklist={mount};
})();
