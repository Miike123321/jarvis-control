"use strict";
(() => {
const el=(tag,cls,text)=>{const x=document.createElement(tag);if(cls)x.className=cls;if(text!==undefined)x.textContent=String(text);return x};
const names={architect:"Архитектор",ba:"Бизнес-аналитик",po:"Product Owner",pm:"Project Manager",secretary:"Документы / презентации",qa:"QA · тестовые сценарии","independent-review":"Независимый контроль"};
const phases={draft:"Черновик",running:"В работе",approved_local:"Локально утверждён"};
let mount,info,busy=false;
function button(text,handler,cls="secondary"){const b=el("button",cls,text);b.type="button";b.onclick=handler;return b}
async function api(path="",body){const r=await fetch("/api/project-intake/workflow"+path,body?{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body),credentials:"same-origin"}:{cache:"no-store"});const result=await r.json();if(!r.ok)throw Error(result.error||"Маршрут недоступен");return result}
function selector(options,value){const s=el("select");for(const [k,label] of Object.entries(options)){const o=el("option","",label);o.value=k;o.selected=k===value;s.append(o)}return s}
function textStatus(message){mount?.querySelector(".role-workflow-status")?.replaceChildren(document.createTextNode(message))}
function render(){
 if(!mount||!info)return;
 const wf=info.workflow,c=wf.config,profiles=wf.profiles;mount.replaceChildren();
 const head=el("div","jpw-item");head.append(el("div","eyebrow","EXECUTABLE / INTAKE"),el("h2","","Рабочий маршрут создания проекта"),el("p","jpw-muted","Версия "+c.version+" · "+c.digest.slice(0,12)+" · новые черновики используют её при создании. Запущенные маршруты неизменны."),button("Обновить",load));mount.append(head);
 const form=el("form","intake-form"),order=selector(info.handoff_options,c.handoff);order.setAttribute("aria-label","Порядок BA и PO");
 const orderRow=el("label","jpw-item");orderRow.append(el("strong","","Порядок передачи"),order,el("small","jpw-muted","Архитектор → BA/PO → PM → выбранные материалы → QA → другой провайдер, контроль → владелец"));form.append(orderRow);
 const focuses={};
 for(const [role,name] of Object.entries(names)){
   const p=profiles[role],row=el("div","jpw-item");row.append(el("strong","",name),el("span","",p.enabled?"Профиль включён":"Профиль отключён: запуск этого маршрута блокируется"),el("small","jpw-muted",p.skill+(role==="independent-review"?" · обязательно; проверяет другая модель":" · "+(p.local_skill_present?"локальный навык найден":"встроенный ограниченный профиль"))));
   if(info.focus_options[role]){const s=selector(info.focus_options[role],c.focus[role]);s.setAttribute("aria-label","Фокус роли "+name);focuses[role]=s;row.append(s)}
   form.append(row)
 }
 form.append(el("p","jpw-muted","Настройки выбираются из проверенных вариантов. Содержимое приватных навыков и свободные инструкции из карточек агентов не отправляются моделям. Контроль и финальное решение нельзя отключить."));
 const save=el("button","primary","Сохранить новую версию");save.type="submit";form.append(save);form.onsubmit=async e=>{e.preventDefault();if(busy)return;const focus=Object.fromEntries(Object.entries(focuses).map(([r,s])=>[r,s.value]));if(!confirm("Сохранить настройки новой версии? Текущие и утверждённые прогоны не изменятся."))return;busy=true;save.disabled=true;try{info=await api("/save",{version:c.version,digest:c.digest,handoff:order.value,focus});render();textStatus("Сохранено. Применяй новую версию из существующего черновика или начни новый.")}catch(e){textStatus(e.message)}finally{busy=false;save.disabled=false}};mount.append(form);
 const drafts=el("section","jpw-item");drafts.append(el("h3","","Последние прогоны"));
 if(!info.drafts.length)drafts.append(el("p","jpw-muted","Пока нет локальных черновиков."));
 for(const d of info.drafts){const row=el("div","jpw-item");row.append(el("strong","",d.name||"Проект без названия"),el("span","jpw-muted",(phases[d.phase]||d.phase)+" · маршрут "+(d.version??"без версии")+(d.current_workflow?" · актуален":" · закреплён за отдельной редакцией")),button("Открыть",()=>window.JarvisProjectIntake?.open(d.id)));drafts.append(row)}
 drafts.append(button("Начать новый проект",()=>window.JarvisProjectIntake?.open(),"primary"));mount.append(drafts,el("p","role-workflow-status pc-error"));
}
async function load(){if(!mount)return;try{info=await api();render()}catch(e){mount.replaceChildren(el("p","pc-error",e.message),button("Повторить",load))}}
function init(){mount=document.getElementById("role-workflow-editor");if(!mount)return;load()}
if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",init);else init();
window.addEventListener("hashchange",()=>{if(location.hash==="#workflow"&&mount&&!busy)load()});
})();
