"use strict";
(()=>{
 const el=document.getElementById("jarvis-setup-mount");if(!el||!window.JarvisSetupWizard)return;
 let wizard,saved=null,busy=false;
 const initial={backendAvailable:false,currentStep:0};
 const extra=document.createElement("section");extra.className="panel";extra.style.padding="18px";extra.hidden=true;el.after(extra);
 const mk=(t,text)=>{const x=document.createElement(t);if(text!==undefined)x.textContent=text;return x};
 async function api(path,body){const r=await fetch(path,body?{method:"POST",headers:{"Content-Type":"application/json"},credentials:"same-origin",body:JSON.stringify(body)}:{cache:"no-store",credentials:"same-origin"});const x=await r.json();if(!r.ok)throw Error(x.error||"Недоступно");return x}
 async function check(){if(busy)return;busy=true;const current=wizard.getState().currentStep;try{const d=await api("/api/setup/status");wizard.update({...d,currentStep:current})}catch(e){wizard.update({...initial,currentStep:current,error:"Проверка недоступна. Подключения не подтверждены."})}finally{busy=false}}
 function closeExtra(){extra.hidden=true;extra.replaceChildren()}
 function button(label,fn){const b=mk("button",label);b.className="secondary";b.type="button";b.onclick=fn;return b}
 function showDrive(){
  extra.replaceChildren();extra.hidden=false;
  extra.append(mk("h3","Google Drive · официальный OAuth"),mk("p","Выбери JSON клиента типа Desktop app, затем подтверди доступ в Google. Файл не отправляется в чат и не сохраняется в браузере. Доступ ограничен drive.file."));
  const file=mk("input");file.type="file";file.accept=".json,application/json";const status=mk("p");
  const go=button("Подключить Drive",async()=>{if(!file.files.length)return;go.disabled=true;try{const f=file.files[0];if(f.size>65536)throw Error("Выбери JSON OAuth клиента.");const data=JSON.parse(await f.text());file.value="";const r=await api("/api/artifacts/drive-connect",{client:data});status.textContent=r.message||"Ожидается согласие Google.";await check()}catch(e){file.value="";status.textContent=e.message||"Не удалось подключить Drive"}finally{go.disabled=false}});
  const verify=button("Проверить Drive",async()=>{verify.disabled=true;try{const r=await api("/api/artifacts/drive-check",{});status.textContent=r.message;await check()}catch(e){status.textContent=e.message}finally{verify.disabled=false}});
  const help=mk("a","Создать Desktop OAuth client ↗");help.href="https://console.cloud.google.com/apis/credentials";help.target="_blank";help.rel="noopener noreferrer";
  extra.append(file,go,verify,button("Закрыть",closeExtra),status,help);api("/api/artifacts/drive-status").then(x=>status.textContent=x.message).catch(()=>{status.textContent="Статус недоступен"});
 }
 async function act(e){
  if(e.action==="check"){await check();return}
  if(e.action==="login"){if(e.stepId==="integrations"){showDrive();return}
   if(e.stepId==="telegram"){location.hash="#watch";return}
   if(e.stepId==="ai-login"){wizard.setError("Для официального входа при необходимости используйте codex login и agy login в Terminal. Подключения проверяются кнопкой Check.",e.stepId);return}
  }
  if(["gateway-watch","launch"].includes(e.stepId)&&["start","stop"].includes(e.action)){
   if(e.action==="stop"&&!confirm("Поставить Watch на паузу и остановить Gateway? Control и личная Пятница останутся доступны."))return;
   if(busy)return;busy=true;try{const r=await api("/api/setup/action",{command:e.action});wizard.clearError();if(e.action==="start"&&e.stepId==="launch"){location.hash="#overview"}}
   catch(err){wizard.setError(err.message,e.stepId)}finally{busy=false;await check()}
  }
 }
 wizard=window.JarvisSetupWizard.mount(el,{data:initial,onPersist:s=>saved=s,onResumeRequest:()=>saved,onAction:act});
 if(location.hash==="#setup")check();window.addEventListener("hashchange",()=>{if(location.hash==="#setup")check();else closeExtra()});
})();
