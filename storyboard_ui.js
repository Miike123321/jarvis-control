"use strict";
(() => {
 function el(tag,cls,text){const x=document.createElement(tag);if(cls)x.className=cls;if(text!==undefined)x.textContent=String(text);return x}
 async function call(path,data){const r=await fetch(path,data?{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(data),credentials:"same-origin"}:{cache:"no-store"});let x;try{x=await r.json()}catch{throw Error("Локальный сервис недоступен")};if(!r.ok)throw Error(x.error||"Операция не выполнена");return x}
 function mount(target,projectId,opts={}){
  let items=[],draft=null,active=0,dirty=false,error="",prepared=null,selected=new Set();
  function field(form,label,value,area=false,required=false){const box=el("label","sb-field",label);const input=el(area?"textarea":"input");input.value=value||"";input.required=required;box.append(input);form.append(box);return input}
  function button(text,handler,cls=""){const b=el("button",cls,text);b.type="button";b.addEventListener("click",handler);return b}
  async function execute(path,data){try{error="";const r=await call(path,{project_id:projectId,...data});if(r.draft){draft=r.draft;dirty=false;prepared=null;active=path.endsWith('/append')?draft.slides.length-1:Math.min(active,draft.slides.length-1);await reload(false)}if(r.plan){prepared=r.plan;render()}}catch(e){error=e.message;const msg=target.querySelector(".sb-message");if(msg)msg.textContent=error;else render()}}
  async function reload(reset=false){try{const x=await call("/api/storyboards?project_id="+encodeURIComponent(projectId));items=x.storyboards||[];if(reset)draft=null;render();if(opts.initialDraftId&&!draft){const id=opts.initialDraftId;opts.initialDraftId=null;await open(id)}}catch(e){error=e.message;render()}}
  async function open(id){if(dirty){error="Сначала сохраните текущий слайд.";renderError();return}try{const x=await call("/api/storyboards/get?project_id="+encodeURIComponent(projectId)+"&id="+encodeURIComponent(id));draft=x.draft;active=0;selected=new Set();prepared=null;render()}catch(e){error=e.message;renderError()}}
  function renderError(){const msg=target.querySelector(".sb-message");if(msg)msg.textContent=error}
  function render(){
   if(!target.isConnected)return;target.replaceChildren();const title=el("h3","","Редактор плана презентации");target.append(title,el("p","sb-muted","Утвердите редакцию, выберите слайды и соберите редактируемый файл с визуалами. Сохранение в Google Drive — отдельное действие."),el("p","sb-message",error));
   const menu=el("div","sb-nav");for(const x of items){const b=button(x.title+" · "+x.slide_count+" слайд(ов)",()=>open(x.id),draft&&draft.id===x.id?"sb-active":"");menu.append(b)}menu.append(button("Новая презентация",()=>{if(dirty){error="Сначала сохраните текущий слайд.";renderError();return}draft=null;prepared=null;render()}));target.append(menu);
   const exports=el("div","artifact-list");target.append(exports);window.JarvisArtifacts?.mount(exports,"project:"+projectId);
   if(!draft){const form=el("form","sb-form");const name=field(form,"Название","",false,true),audience=field(form,"Аудитория",""),first=field(form,"Название первого слайда","",false,true);const submit=el("button","sb-primary","Создать черновик");submit.type="submit";form.append(submit);form.addEventListener("submit",e=>{e.preventDefault();execute("/api/storyboards/create",{title:name.value,audience:audience.value,language:"ru",slides:[{title:first.value,content:"",visual:"",sources:[]}]})});target.append(form);return;}
   const meta=el("div","sb-meta");meta.append(el("strong","",draft.title),el("span","sb-muted","Редакция "+draft.revision+(draft.approved_revision===draft.revision?" · Утверждена":" · Черновик")));target.append(meta);
   const nav=el("div","sb-nav");draft.slides.forEach((s,i)=>nav.append(button((i+1)+". "+s.title,()=>{if(dirty){error="Сохраните изменения слайда перед переключением.";renderError();return}active=i;render()},i===active?"sb-active":"")));
   nav.append(button("+ Слайд",()=>{if(dirty){error="Сначала сохраните текущий слайд.";renderError();return}execute("/api/storyboards/append",{id:draft.id,expected_revision:draft.revision,slide:{title:"Новый слайд",content:"",visual:"",sources:[]}})}));target.append(nav);
   const s=draft.slides[active],form=el("form","sb-form"),heading=field(form,"Заголовок слайда",s.title,false,true),content=field(form,"Что написать",s.content,true),visual=field(form,"Что нарисовать",s.visual,true),sources=field(form,"Ссылки на источники (по строкам)",(s.sources||[]).join("\n"),true);
   for(const i of [heading,content,visual,sources])i.addEventListener("input",()=>{dirty=true;prepared=null});
   const actions=el("div","sb-nav");const save=el("button","sb-primary","Сохранить только этот слайд");save.type="submit";actions.append(save,button("Отменить несохранённые правки",()=>{dirty=false;error="";render()}));form.append(actions);
   form.addEventListener("submit",e=>{e.preventDefault();execute("/api/storyboards/edit",{id:draft.id,slide_id:s.id,expected_revision:draft.revision,patch:{title:heading.value,content:content.value,visual:visual.value,sources:sources.value.split("\n").map(x=>x.trim()).filter(Boolean)}})});target.append(form);
   const approved=el("div","sb-approve");approved.append(button("Утвердить эту редакцию",()=>{if(dirty){error="Сначала сохраните правки.";renderError();return}execute("/api/storyboards/approve",{id:draft.id,expected_revision:draft.revision})},"sb-primary"));
   if(draft.approved_revision===draft.revision){approved.append(el("p","sb-muted","Выберите слайды для генерации:"));for(const sl of draft.slides){const label=el("label","sb-check");const check=el("input");check.type="checkbox";check.checked=selected.has(sl.id);check.addEventListener("change",()=>{if(check.checked)selected.add(sl.id);else selected.delete(sl.id)});label.append(check,document.createTextNode(sl.title));approved.append(label)}
      approved.append(button("Выбрать все",()=>{if(dirty){error="Сначала сохраните правки.";renderError();return}selected=new Set(draft.slides.map(s=>s.id));render()}));
      approved.append(button("Сгенерировать редактируемый PPTX",async()=>{if(dirty){error="Сохраните правки.";renderError();return}try{await window.JarvisArtifacts.generate("storyboard",{project_id:projectId,id:draft.id,revision:draft.revision,selected:[...selected]});exports._refreshArtifacts?.();}catch(e){error=e.message;renderError()}},"sb-primary"));
      approved.append(button("Подготовить план генерации",()=>{if(dirty){error="Сохраните правки.";renderError();return}execute("/api/storyboards/plan",{id:draft.id,expected_revision:draft.revision,selected:[...selected]})}));
   }target.append(approved);
   if(prepared){target.append(el("h4","","План выбранных слайдов · не сгенерирован"),el("pre","sb-plan",JSON.stringify(prepared,null,2)))}
  }
  target._jarvisStoryboardOpen=open;target._jarvisStoryboardResume=()=>{if(!target.children.length)render()};
  reload();
 }
 window.JarvisStoryboard={mount};
})();
