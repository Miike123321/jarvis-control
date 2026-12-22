"use strict";
(() => {
 function el(tag,cls,text){const x=document.createElement(tag);if(cls)x.className=cls;if(text!==undefined)x.textContent=String(text);return x}
 function safe(v){try{const u=new URL(v);return u.protocol==="https:"&&!u.username&&!u.password?u.href:null}catch{return null}}
 function link(obj){const url=safe(obj.url);if(!url)return null;const a=el("a","pb-link",(obj.label||"Источник")+" ↗");a.href=url;a.target="_blank";a.rel="noopener noreferrer";return a}
 async function load(id){try{const r=await fetch("/api/project-workspace/context?project_id="+encodeURIComponent(id),{cache:"no-store"});if(!r.ok)return null;return await r.json()}catch{return null}}
 function render(panel,section,data){
  const blocks=data?.sections?.[section];if(!Array.isArray(blocks)||!blocks.length)return false;
  panel.append(el("p","pb-asof","Сверенный срез источников · "+(data.verified_at||"дата неизвестна")));
  for(const b of blocks){
   const card=el("article","pb-block");card.append(el("h3","",b.title||""));
   if(b.body&&!(Array.isArray(b.slides)&&b.slides.length))card.append(el("p","pb-text",b.body));
   if(Array.isArray(b.headers)&&Array.isArray(b.rows)){
    const box=el("div","pb-table-wrap"),table=el("table","pb-table"),head=el("thead"),tr=el("tr");
    for(const h of b.headers)tr.append(el("th","",h));head.append(tr);table.append(head);
    const body=el("tbody");for(const row of b.rows){const tr=el("tr");for(const cell of row)tr.append(el("td","",cell));body.append(tr)}table.append(body);box.append(table);card.append(box)
   }
   if(Array.isArray(b.slides)&&b.slides.length){
    let at=0;const wrap=el("div","pb-deck"),picture=el("img","pb-slide"),label=el("strong",""),nav=el("div","pb-deck-nav"),prev=el("button","","‹"),next=el("button","","›"),select=el("select"),original=el("a","pb-link","Открыть оригинал ↗"),full=el("button","","Во весь экран");
    for(const [i,s] of b.slides.entries()){const o=el("option","",s.number+". "+s.title);o.value=String(i);select.append(o)}
    original.target="_blank";original.rel="noopener noreferrer";
    function show(){const s=b.slides[at];label.textContent=s.number+" / "+b.slides.length+" · "+s.title;picture.alt=s.title;picture.src="/api/project-workspace/assets/"+encodeURIComponent(data.project_id)+"/"+encodeURIComponent(s.asset);select.value=String(at);prev.disabled=at===0;next.disabled=at===b.slides.length-1;const u=safe(s.url);if(u)original.href=u;else original.removeAttribute("href")}
    prev.type=next.type=full.type="button";prev.setAttribute("aria-label","Предыдущий слайд или схема");next.setAttribute("aria-label","Следующий слайд или схема");select.setAttribute("aria-label","Выбрать слайд или схему");prev.onclick=()=>{if(at>0){at--;show()}};next.onclick=()=>{if(at<b.slides.length-1){at++;show()}};select.onchange=()=>{at=Number(select.value);show()};full.onclick=()=>{if(picture.requestFullscreen)picture.requestFullscreen().catch(()=>{})};nav.append(prev,select,next,full,original);wrap.append(label,nav,picture);card.append(wrap);show();if(b.body)card.append(el("p","pb-text pb-deck-note",b.body))
   }
   if(Array.isArray(b.links)&&b.links.length){const list=el("div","pb-links");for(const x of b.links){const a=link(x);if(a)list.append(a)}card.append(list)}
   panel.append(card);
  }
  return true
 }
 window.JarvisProjectBundle={load,render};
})();
