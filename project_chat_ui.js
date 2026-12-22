"use strict";
(() => {
 function el(tag,cls,text){const x=document.createElement(tag);if(cls)x.className=cls;if(text!==undefined)x.textContent=String(text);return x}
 const drafts=new Map();
 function mount(target,projectId){
  let items=[],poll=null,pending=false,requestId=null,lastMessage='';
  const title=el("div","pc-head");title.append(el("span","pc-avatar","✦"),el("div","pc-heading"));title.lastChild.append(el("strong","","J.A.R.V.I.S."),el("span","pc-muted","Ассистент проекта №"+projectId));
  const transcript=el("div","pc-log");transcript.setAttribute("aria-live","polite");
  const form=el("form","pc-form");const input=el("textarea","");input.placeholder="Напишите вопрос или что изменить в этом проекте…";input.rows=4;input.value=drafts.get(projectId)||"";input.addEventListener("input",()=>drafts.set(projectId,input.value));input.maxLength=4000;input.setAttribute("aria-label","Сообщение по проекту");const send=el("button","pc-send","Отправить");send.type="submit";const note=el("p","pc-note","⌘ ↵ отправить · Изменения источников только после согласования.");const error=el("p","pc-error");form.append(input,send);target.append(title,transcript,form,note,error);
  async function call(data){const r=await fetch("/api/project-chat"+(!data?"?project_id="+encodeURIComponent(projectId):""),data?{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(data),credentials:"same-origin"}:{cache:"no-store"});let x;try{x=await r.json()}catch{throw Error("Обсуждение недоступно")}if(!r.ok)throw Error(x.error||"Не удалось");return x}
  function render(){
   transcript.replaceChildren();
   if(!items.length)transcript.append(el("p","pc-muted","Задайте вопрос JARVIS или опишите изменение обычным языком."));
   for(const m of items){const user=el("div","pc-message pc-user");user.append(el("span","pc-label","Вы"),el("p","",m.body));transcript.append(user);
    if(m.answer){const a=el("div","pc-message pc-assistant");a.append(el("span","pc-label",m.status==="blocked"?"Требует внимания":"J.A.R.V.I.S."),el("p","",m.answer));transcript.append(a)}
    else if(m.status==="queued"||m.status==="running")transcript.append(el("p","pc-muted",m.status==="running"?"JARVIS разбирает вопрос…":"В очереди…"))
   }
   pending=items.some(m=>m.status==="queued"||m.status==="running");send.disabled=pending;send.textContent=pending?"Обработка…":"Отправить";transcript.scrollTop=transcript.scrollHeight;
  }
  async function refresh(){if(!target.isConnected){if(poll)clearTimeout(poll);return}try{const x=await call();items=Array.isArray(x.messages)?x.messages:[];render();error.textContent=""}catch(e){error.textContent=e.message}finally{if(target.isConnected&&pending)poll=setTimeout(refresh,2000)}}
  form.addEventListener("submit",async e=>{e.preventDefault();if(pending||!input.value.trim())return;const value=input.value;send.disabled=true;pending=true;
   try{if(!requestId||lastMessage!==value){requestId=(globalThis.crypto?.randomUUID?.()||("msg-"+Date.now()+"-"+Math.random().toString(36).slice(2)));lastMessage=value;}await call({project_id:projectId,request_id:requestId,message:value});requestId=null;lastMessage='';input.value="";drafts.delete(projectId);error.textContent="";await refresh()}catch(e){pending=false;send.disabled=false;error.textContent=e.message}
  });
  input.addEventListener("keydown",e=>{if(e.key==="Enter"&&(e.metaKey||e.ctrlKey)){e.preventDefault();form.requestSubmit()}});
  // Mount is appended before the dialog is inserted; schedule the initial fetch.
  setTimeout(refresh,0);
 }
 window.JarvisProjectChat={mount};
})();
