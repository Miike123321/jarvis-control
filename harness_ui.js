"use strict";
(()=>{
 const $=s=>document.querySelector(s), el=(t,c,v)=>{const e=document.createElement(t);if(c)e.className=c;if(v!==undefined)e.textContent=String(v);return e};
 const names={cloud:"Dot · облачные источники",offline:"Пятница · Offline",chat:"Диалог проекта",intake:"Создание проекта",export:"Сборка файла",remote:"Удалённая задача"};
 const labels={queued:"В очереди",running:"В работе",succeeded:"Завершено",done:"Завершено",failed:"Ошибка",blocked:"Нужна проверка",needs_check:"Результат не подтверждён",needs_approval:"Ждёт решения",rejected:"Отклонено",cancelled:"Отменено"};
 let fetching=false;
 function render(d){
  const root=$("#harness-main"),badge=$("#harness-overview");if(!root||!badge)return;
  let active=(d.counts.queued||0)+(d.counts.running||0);
  const action=(d.counts.blocked||0)+(d.counts.failed||0)+(d.counts.needs_check||0)+(d.counts.needs_approval||0);
  badge.textContent="Очередь: "+active+" в работе · "+action+" требует внимания";badge.hidden=!active&&!action;
  if(location.hash!=="#runs"&&location.hash!=="#resources")return;
  root.replaceChildren();const metrics=el("div","harness-grid");
  for(const [k,v] of [["В очереди",d.counts.queued||0],["В работе",d.counts.running||0],["Требуют внимания",action],["Завершённые", (d.counts.done||0)+(d.counts.succeeded||0)]]){const m=el("article","gateway-metric");m.append(el("span","jpw-muted",k),el("strong","",v));metrics.append(m)}
  if(d.routing){for(const [name,v] of Object.entries(d.routing.model_execution_24h||{}))root.append(el("p","jpw-muted","Общий журнал "+name+" · "+v.completed+"/"+v.jobs+" завершено · "+v.blocked+" остановлено · "+v.uncertain+" неопределённых · "+(v.samples?v.tokens+" токенов в "+v.samples+" отчётах":"нет отчётов токенов")));const counts=d.routing.routes_24h||{},r=el("p","jpw-muted","Маршруты за 24ч: реестр "+(counts.direct||0)+" · Qwen "+(counts.qwen||0)+" · Codex "+(counts.codex||0)+" · Dot "+(counts.cloud||0)+". Без платных модельных API.");root.append(r);for(const [name,v] of Object.entries(d.routing.gateway_24h||{}))root.append(el("p","jpw-muted",name+" · "+v.completed+"/"+v.jobs+" запросов завершено · "+(v.token_samples?v.tokens+" токенов в "+v.token_samples+" отчётах":"провайдер не передал токены")))}
  root.append(metrics,el("p","jpw-muted","Принятые задачи восстанавливаются из локальных очередей. Неясные результаты после сбоя не повторяются автоматически. Последние записи, без текста заданий и ключей."));
  if(d.warnings?.length)root.append(el("p","pc-error","Часть очередей не удалось прочитать: "+d.warnings.join(", ")));
  if(!d.items.length)root.append(el("p","jpw-muted","Нет записей."));
  const list=el("div","harness-list");
  for(const r of d.items){const row=el("article","watch-alert"),top=el("div","watch-alert-top");top.append(el("strong","",names[r.kind]||r.kind),el("span","watch-state",labels[r.status]||r.status));row.append(top);
   row.append(el("span","jpw-muted",new Date(r.updated*1000).toLocaleString("ru",{timeZone:"Europe/Kyiv"})+(r.step?" · "+r.step:"")+(r.attempts===null?"":" · попыток: "+r.attempts)));
   if(r.project){const a=el("a","secondary","Открыть проект №"+r.project+" →");a.href="/?project="+encodeURIComponent(r.project)+"#overview";row.append(a)}
   else if(r.reference)row.append(el("span","jpw-muted","ID: "+r.reference.slice(0,28)));
   list.append(row)
  }
  root.append(list)
 }
 async function refresh(){if(fetching||document.hidden)return;fetching=true;try{const r=await fetch("/api/harness",{cache:"no-store"});if(!r.ok)throw Error();render(await r.json())}catch{if(location.hash==="#runs")$("#harness-main")?.replaceChildren(el("p","pc-error","Очереди недоступны. Повторная проверка через несколько секунд."))}finally{fetching=false}}
 window.addEventListener("hashchange",refresh);document.addEventListener("DOMContentLoaded",refresh);setInterval(refresh,10000)
})();
