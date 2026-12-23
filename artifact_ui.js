"use strict";
(() => {
 const el=(tag,cls,text)=>{const x=document.createElement(tag);if(cls)x.className=cls;if(text!==undefined)x.textContent=String(text);return x};
 async function api(path,body){const r=await fetch("/api/artifacts"+path,body?{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body),credentials:"same-origin"}:{cache:"no-store"});const x=await r.json();if(!r.ok)throw Error(x.error||"Сервис файлов недоступен");return x}
 const generate=(kind,body)=>api("/"+kind,body);
 function authPanel(){
  const panel=el("div","artifact-auth"),note=el("p","jpw-muted","Один раз подключите Google Drive: локальный OAuth клиент Desktop app, разрешение только drive.file.");
  const docs=el("a","", "Как подготовить OAuth клиент");docs.href="https://developers.google.com/workspace/guides/create-credentials";docs.target="_blank";docs.rel="noopener noreferrer";
  const input=el("input","");input.type="file";input.accept="application/json,.json";input.setAttribute("aria-label","OAuth client JSON");const open=el("button","secondary","Войти в Google Drive");open.type="button";const check=el("button","secondary","Проверить подключение");check.type="button";
  let busy=false;const msg=el("p","pc-note");panel.append(note,docs,input,open,check,msg);
  function show(x){msg.textContent=x.message||"";if(x.status==="authorizing"&&panel.isConnected)setTimeout(async()=>{if(panel.isConnected)try{show(await api("/drive-status"))}catch(e){msg.textContent=e.message}},2500)}
  open.onclick=async()=>{if(busy)return;const f=input.files?.[0];if(!f||f.size>15000){msg.textContent="Выберите JSON вашего Desktop OAuth клиента.";return}busy=true;open.disabled=true;try{const client=JSON.parse(await f.text());input.value="";show(await api("/drive-connect",{client}))}catch(e){input.value="";msg.textContent=e.message}finally{busy=false;open.disabled=false}};
  check.onclick=async()=>{if(busy)return;busy=true;check.disabled=true;try{show(await api("/drive-check",{}))}catch(e){msg.textContent=e.message}finally{busy=false;check.disabled=false}};
  setTimeout(async()=>{if(panel.isConnected)try{show(await api("/drive-status"))}catch{}},0);return panel
 }
 function mount(target,scope){
  let busy=false,timer=null,records=[],error="";
  const render=()=>{
   if(!target.isConnected)return;target.replaceChildren(el("h3","","Готовые материалы"));
   if(error)target.append(el("p","pc-error",error));
   if(!records.length){target.append(el("p","jpw-muted","После утверждения и генерации здесь появятся редактируемые файлы."));return}
   for(const r of records){
    const card=el("article","artifact-file"),bar=el("div","artifact-file-bar");bar.append(el("strong","",r.title+" · "+r.kind.toUpperCase()),el("span","jpw-muted",r.state==="ready"?"Готово · редакция "+r.revision.slice(0,10):r.state==="failed"||r.state==="blocked"?"Остановлено":"Генерация…"));card.append(bar);
    if(r.error)card.append(el("p","pc-note",r.error));if(r.quality){const q=r.quality;const badge=el("span","pc-quality "+q.status,q.status==="passed"?"Независимый контроль пройден":q.status==="approved_intake"?"Утверждённый пакет":q.status==="local_validated"?"Локальная проверка":"Контроль остановил");card.append(badge);if(q.reviewer)card.append(el("span","jpw-muted"," "+q.author+" → "+q.reviewer));for(const issue of (q.issues||[]).filter(x=>x.severity==="block"))card.append(el("p","pc-note",issue.reason))}
    if(r.state==="ready"){
     const actions=el("div","artifact-actions"),a=el("a","secondary","Скачать "+r.kind.toUpperCase());a.href="/api/artifacts/file?scope="+encodeURIComponent(scope)+"&id="+encodeURIComponent(r.id);a.download=r.id+"."+r.kind;actions.append(a);
     if(r.cloud_state==="verified"&&r.remote_url){try{const u=new URL(r.remote_url);if(u.protocol==="https:"&&u.hostname==="docs.google.com"){const link=el("a","primary","Открыть в Google "+(r.kind==="pptx"?"Slides":"Docs"));link.href=u.href;link.target="_blank";link.rel="noopener noreferrer";actions.append(link)}}catch{}}
     else if(r.cloud_state==="dot_queued"||r.cloud_state==="dot_needs_check"){actions.append(el("span","jpw-muted",r.cloud_state==="dot_queued"?"Dot · сохранение в очереди (до 30 мин)":"Dot · результат требует проверки, повтор исключён"))}
     else {const check=["needs_check","uploading"].includes(r.cloud_state),b=el("button","secondary",check?"Проверить загрузку":"Сохранить в Google Drive");b.type="button";b.disabled=busy;b.onclick=async()=>{if(busy)return;busy=true;error="";b.disabled=true;try{const x=await api(check?"/check":"/publish",{scope,id:r.id});records=records.map(v=>v.id===r.id?x.artifact:v);render()}catch(e){error=e.message;render()}finally{busy=false;render()}};actions.append(b);if(!check){const dot=el("button","secondary","Сохранить через Dot");dot.type="button";dot.disabled=busy;dot.onclick=async()=>{if(busy)return;busy=true;error="";dot.disabled=true;try{const x=await api("/dot-publish",{scope,id:r.id});records=records.map(v=>v.id===r.id?x.artifact:v);await refresh()}catch(e){error=e.message;render()}finally{busy=false;render()}};actions.append(dot)}}
     card.append(actions);
     if(r.cloud_state==="auth_required")card.append(authPanel());
    }else if(["queued","running"].includes(r.state)){const b=el("button","secondary","Продолжить очередь");b.type="button";b.onclick=async()=>{try{await api("/resume",{scope,id:r.id});await refresh()}catch(e){error=e.message;render()}};card.append(b)}
    target.append(card)
   }
  };
  async function refresh(){if(timer)clearTimeout(timer);if(!target.isConnected)return;try{records=(await api("?scope="+encodeURIComponent(scope))).artifacts||[];error="";render()}catch(e){error=e.message;render()}finally{if(target.isConnected&&records.some(x=>["queued","running"].includes(x.state)||x.cloud_state==="dot_queued"))timer=setTimeout(refresh,1600)}}
  target._refreshArtifacts=refresh;setTimeout(refresh,0);return refresh;
 }
 window.JarvisArtifacts={generate,mount};
})();
