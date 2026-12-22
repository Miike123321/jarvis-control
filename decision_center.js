"use strict";
(() => {
  function createCenter(mount,scope=""){if(!mount)return;
  let projects=[],items=[],preferred=scope,loading=false;
  function el(tag,cls,text){const x=document.createElement(tag);if(cls)x.className=cls;if(text!==undefined)x.textContent=String(text);return x}
  function safeLink(v){try{const u=new URL(v);return u.protocol==="https:"&&!u.username&&!u.password?u.href:null}catch{return null}}
  async function call(path,data){const r=await fetch(path,data?{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(data),credentials:"same-origin"}:{cache:"no-store"});let x;try{x=await r.json()}catch{throw Error("Локальный сервис недоступен")};if(!r.ok)throw Error(x.error||"Операция не выполнена");return x}
  function field(form,label,type,placeholder){const box=el("label","dc-field",label);const input=el(type==="textarea"?"textarea":"input");if(type!=="textarea")input.type=type;input.placeholder=placeholder||"";input.required=true;box.append(input);form.append(box);return input}
  function selectProject(all=false){const s=el("select","");if(all&&!scope){const o=el("option","","Все проекты");o.value="";s.append(o)}for(const p of projects.filter(p=>!scope||p.id===scope)){const o=el("option","",p.name);o.value=p.id;s.append(o)}if(preferred)s.value=preferred;return s}
  function render(){
   mount.replaceChildren();const hero=el("div","dc-head");hero.append(el("h2","",scope?"Решения проекта":"Центр решений"),el("p","dc-muted","Предложения, требующие решения PM/PO. Запись решения локальная: исходные документы и задачи не изменяются."));
   const notice=el("p","dc-message");hero.append(notice);mount.append(hero);
   const form=el("form","dc-form");form.append(el("h3","","Новое решение"));const pr=selectProject();if(!scope)form.append(el("label","dc-muted","Проект"),pr);
   const q=field(form,"Что решить?","text","Например, утвердить границы этапа");
   const src=field(form,"Источник","url","https://…");
   const reason=field(form,"Почему нужно решение?","textarea","Контекст и последствия");
   const options=field(form,"Варианты решения (по одному на строке)","textarea","Вариант А\nВариант Б");
   const create=el("button","dc-primary","Добавить на рассмотрение");create.type="submit";create.disabled=!projects.length;form.append(create);
   form.addEventListener("submit",async e=>{e.preventDefault();create.disabled=true;try{await call("/api/decisions/create",{project_id:pr.value,question:q.value,source_url:src.value,reason:reason.value,options:options.value.split("\n").map(x=>x.trim()).filter(Boolean)});preferred=pr.value;await load();}catch(e){notice.textContent=e.message;create.disabled=false}});
   const disclosure=el("details","cockpit-create-decision");disclosure.append(el("summary","","＋ Новое решение"),form);mount.append(disclosure);
   const toolbar=el("div","dc-bar");toolbar.append(el("h3","","Решения"));const filter=selectProject(true);if(!scope)toolbar.append(filter);mount.append(toolbar);const list=el("div","dc-list");mount.append(list);
   function draw(){
    list.replaceChildren();const rows=items.filter(d=>scope?d.project_id===scope:!filter.value||d.project_id===filter.value);
    if(!rows.length)list.append(el("p","dc-muted","Нет записей по выбранному проекту."));
    for(const d of rows){
      const card=el("article","dc-card");const name=projects.find(p=>p.id===d.project_id)?.name||d.project_id;
      const tags=el("div","dc-meta");tags.append(el("span","",name),el("span","dc-chip",({proposed:"Ожидает решения",approved:"Утверждено",rejected:"Отклонено",deferred:"Отложено"})[d.status]||d.status));
      card.append(tags,el("h3","",d.question),el("p","",d.reason));
      const url=safeLink(d.source_url);if(url){const a=el("a","dc-link","Источник ↗");a.href=url;a.target="_blank";a.rel="noopener noreferrer";card.append(a)}
      if(d.status==="approved"||d.status==="rejected"){card.append(el("p","dc-muted","Решение: "+(d.choice||"Отклонено")+(d.note?" · "+d.note:"")));list.append(card);continue}
      if(d.followup)card.append(el("p","dc-muted","Проверить снова: "+d.followup));
      const choice=el("select","");for(const x of d.options||[]){const o=el("option","",x);o.value=x;choice.append(o)}card.append(choice);
      const note=el("input","");note.placeholder="Комментарий (необязательно)";card.append(note);
      const followup=el("input","");followup.type="date";followup.setAttribute("aria-label","Дата повторной проверки");card.append(followup);
      const controls=el("div","dc-actions");
      for(const [status,label] of [["approved","Утвердить"],["rejected","Отклонить"],["deferred","Отложить"]]){
       const b=el("button",status==="approved"?"dc-primary":"",label);b.type="button";b.addEventListener("click",async()=>{for(const x of controls.children)x.disabled=true;try{await call("/api/decisions/resolve",{id:d.id,expected_revision:d.revision,status,choice:status==="approved"?choice.value:"",note:note.value,followup:status==="deferred"?followup.value:""});await load()}catch(e){notice.textContent=e.message;for(const x of controls.children)x.disabled=false}});controls.append(b)
      }card.append(controls);list.append(card);
    }
   }
   filter.addEventListener("change",()=>{preferred=filter.value;draw()});draw();
  }
  async function load(){if(loading)return;loading=true;try{const [p,d]=await Promise.all([call("/api/projects"),call("/api/decisions")]);projects=Array.isArray(p.projects)?p.projects:[];items=Array.isArray(d.decisions)?d.decisions:[];render()}catch(e){mount.replaceChildren(el("p","dc-message",e.message))}finally{loading=false}}
  return {load,focus(id){preferred=String(id||"");load()}};
  }
  const global=createCenter(document.getElementById("jarvis-decisions"));
  window.JarvisDecisionCenter={focusProject(id){global?.focus(id);if(location.hash!=="#decisions")location.hash="#decisions"},mountProject(target,id){createCenter(target,String(id)).load()}};
  if(location.hash==="#decisions")global?.load();window.addEventListener("hashchange",()=>{if(location.hash==="#decisions")global?.load()});
})();
