/* Original JARVIS depth-projected 3D sphere. No CDN, WebGL, or external assets.
 * The procedural decorative network does not claim to depict actual active calls.
 * Live status/real module graph remain in the adjacent topology HUD. */
(function(global){
 "use strict";
 const N=176, CAM=3.85, W=400, H=300, CX=200, CY=150, R=113, TAU=Math.PI*2;
 const clamp=(x,a,b)=>Math.max(a,Math.min(b,x));
 function norm(p){const l=Math.hypot(p[0],p[1],p[2])||1;return [p[0]/l,p[1]/l,p[2]/l]}
 function random(i){const x=Math.sin((i+13)*78.233)*43758.5453;return x-Math.floor(x)}
 function rotation(ax,ay,az){
  const cx=Math.cos(ax),sx=Math.sin(ax),cy=Math.cos(ay),sy=Math.sin(ay),cz=Math.cos(az),sz=Math.sin(az);
  return p=>{const x=p[0],y=p[1]*cx-p[2]*sx,z=p[1]*sx+p[2]*cx;
   const x2=x*cy+z*sy,z2=-x*sy+z*cy;
   return [x2*cz-y*sz,x2*sz+y*cz,z2]}
 }
 function rotate(p,ax,ay,az){return rotation(ax,ay,az)(p)}
 function project(p,cam=CAM,r=R){
  const depth=p[2],scale=cam/Math.max(.2,cam-depth);
  return {x:CX+p[0]*r*scale,y:CY+p[1]*r*scale,z:depth,scale};
 }
 function opacity(z){return clamp(z<0?.06+.09*(z+1):.34+.53*z,.03,.9)}
 function mix(a,b,t,r=1){const n=norm([a[0]*(1-t)+b[0]*t,a[1]*(1-t)+b[1]*t,a[2]*(1-t)+b[2]*t]);return n.map(v=>v*r)}
 function globe(count=N){
  const nodes=[],golden=Math.PI*(3-Math.sqrt(5));
  for(let i=0;i<count;i++){
   const y=clamp(1-2*(i+.5)/count+(random(i+count)-.5)*.035,-.998,.998),theta=golden*i+(random(i)-.5)*.56,rr=Math.sqrt(1-y*y);
   nodes.push({p:[rr*Math.cos(theta),y,rr*Math.sin(theta)],accent:random(i*7+6)>.86,large:random(i*11+31)>.73});
  }
  const pairs=new Set(),edges=[];
  for(let i=0;i<count;i++){
   const a=nodes[i].p,dist=nodes.map((n,j)=>({j,d:j===i?Infinity:Math.hypot(a[0]-n.p[0],a[1]-n.p[1],a[2]-n.p[2])})).sort((p,q)=>p.d-q.d);
   const k=random(i+200)>.58?5:4;
   for(const {j,d} of dist.slice(0,k)){
    if(d>.65)continue;const key=i<j?i+":"+j:j+":"+i;if(pairs.has(key))continue;pairs.add(key);
    const path=Array.from({length:5},(_,n)=>mix(a,nodes[j].p,n/4));
    edges.push({a:i,b:j,path,accent:nodes[i].accent&&random(i+j)>.35});
   }
  }
  return {nodes,edges};
 }
 function ring(radius, ax, ay,az,phase=0, count=96){
  const pts=[];
  for(let i=0;i<=count;i++){const t=i/count*TAU+phase;pts.push(rotate([Math.cos(t)*radius,Math.sin(t)*radius,0],ax,ay,az))}
  return pts;
 }
 const data=globe();
 const meridians=[ring(1,0,0,0),ring(1,.82,0,-.31),ring(1,-.86,.4,.57),ring(1,.22,1.31,.2),ring(1,1.1,-.55,-.41),ring(1,-.3,.72,1.1)];
 // Physical latitude shells make the sphere's curved near and far faces legible.
 for(const y of [-.80,-.55,-.25,.13,.46,.72]){
  const r=Math.sqrt(1-y*y);
  meridians.push(Array.from({length:73},(_,i)=>[Math.cos(i/72*TAU)*r,y,Math.sin(i/72*TAU)*r]));
 }
 const orbits=[
  {p:ring(1.19,.88,.3,-.49,.4,132),cyan:false},
  {p:ring(1.27,-.94,.6,.49,1.3,132),cyan:false},
  {p:ring(1.32,.36,1.09,.08,.7,120),cyan:true}
 ];
 function line(ctx,x,y,xx,yy){ctx.moveTo(x,y);ctx.lineTo(xx,yy)}
 function circle(ctx,x,y,r,fill,stroke,w=1){
  ctx.beginPath();ctx.arc(x,y,r,0,TAU);
  if(fill){ctx.fillStyle=fill;ctx.fill()}
  if(stroke){ctx.strokeStyle=stroke;ctx.lineWidth=w;ctx.stroke()}
 }
 function radial(ctx,x,y,r,stops){
  const g=ctx.createRadialGradient(x,y,0,x,y,r);
  for(const [at,color] of stops)g.addColorStop(at,color);
  return g;
 }
 function drawBuckets(ctx,groups,kind,front){
  const n=groups.length;
  for(let b=0;b<n;b++){
   const g=groups[b];if(!g.length)continue;
   const weight=(b%4+1)/4,blue=b>=4;
   // Backside filament is visible through the translucent shell but muted.
   const a=kind==="mesh"?(front?.25+weight*.48:.04+weight*.10)
     :kind==="grid"?(front?.07+weight*.20:.01+weight*.055)
     :(front?.2+weight*.49:.07+weight*.14);
   const rgb=blue?"126,220,226":kind==="orbit"?"255,198,116":"242,174,87";
   ctx.strokeStyle="rgba("+rgb+","+a+")";ctx.lineWidth=kind==="mesh"?.62+weight*.66:kind==="grid"?.48:.64+weight*.75;
   ctx.lineCap="round";ctx.beginPath();
   for(const p of g)line(ctx,p[0].x,p[0].y,p[1].x,p[1].y);
   ctx.stroke();
  }
 }
 function bucketize(paths,ax,ay,az,kind){
  const bg=Array.from({length:8},()=>[]),fg=Array.from({length:8},()=>[]),transform=rotation(ax,ay,az);
  for(const [pi,d] of paths.entries()){
   const pts=d.p||d.path||d,projected=pts.map(p=>project(transform(p)));
   for(let i=1;i<projected.length;i++){
    // Intentional circuit gaps on the orbits, no claims of real telemetry.
    if(kind==="orbit"&&((i+pi*17)%19<3||(i+pi*13)%41===0))continue;
    const a=projected[i-1],b=projected[i],depth=(a.z+b.z)/2,front=depth>0;
    const k=clamp(Math.floor(Math.abs(depth)*3.3),0,3)+(d.accent||d.cyan?4:0);
    (front?fg:bg)[k].push([a,b]);
   }
  }
  return [bg,fg];
 }
 function hud(ctx){
  ctx.strokeStyle="rgba(98,181,196,.30)";ctx.lineWidth=.8;ctx.beginPath();
  for(const [x,y,sx,sy] of [[24,26,1,1],[376,26,-1,1],[24,274,1,-1],[376,274,-1,-1]]){
   ctx.moveTo(x,y+sy*17);ctx.lineTo(x,y);ctx.lineTo(x+sx*46,y);
  }
  for(const [x,y,sx] of [[24,96,1],[376,96,-1],[24,204,1],[376,204,-1]]){
   ctx.moveTo(x,y);ctx.lineTo(x+sx*24,y);ctx.lineTo(x+sx*34,y+(y<150?11:-11));
  }
  ctx.stroke();
  ctx.strokeStyle="rgba(226,177,105,.20)";ctx.lineWidth=.7;ctx.beginPath();
  for(let i=0;i<68;i++){
   const a=i/68*TAU,ra=i%4===0?139:142,rb=146;
   line(ctx,CX+Math.cos(a)*ra,CY+Math.sin(a)*ra,CX+Math.cos(a)*rb,CY+Math.sin(a)*rb);
  }
  ctx.stroke();
  ctx.strokeStyle="rgba(211,180,128,.16)";ctx.lineWidth=.7;ctx.setLineDash([3,9]);circle(ctx,CX,CY,148,null,ctx.strokeStyle,.7);ctx.setLineDash([]);
 }
 function drawNodes(ctx,nodes,front){
  for(const n of nodes){
   const p=n.xy;if((p.z>0)!==front)continue;
   const a=opacity(p.z),blue=n.accent;
   if(front&&n.large)circle(ctx,p.x,p.y,3.4*p.scale,"rgba("+(blue?"117,224,231":"255,182,73")+",.11)");
   circle(ctx,p.x,p.y,(n.large?1.55:.8)*p.scale,"rgba("+(blue?"164,248,248":"255,214,140")+","+a+")");
   if(front&&n.large&&p.z>.38)circle(ctx,p.x,p.y,.65*p.scale,blue?"rgba(226,255,255,.80)":"rgba(255,246,215,.82)");
  }
 }
 function render(ctx,seconds=0,state="unknown"){
  const t=seconds,ax=.48+Math.sin(t*.14)*.11,ay=.68+t*.115,az=-.19+t*.016;
  ctx.clearRect(0,0,W,H);
  circle(ctx,CX,CY,148,radial(ctx,CX,CY,148,[[0,"rgba(236,156,51,.22)"],[.48,"rgba(141,82,20,.15)"],[.8,"rgba(185,94,29,.09)"],[1,"rgba(111,51,9,0)"]]));
  hud(ctx);
  const [backOrbit,frontOrbit]=bucketize(orbits,.14,-t*.034,.05+t*.014,"orbit");
  drawBuckets(ctx,backOrbit,"orbit",false);
  const outline=R*CAM/Math.sqrt(CAM*CAM-1);
  const shade=ctx.createRadialGradient(CX-28,CY-40,7,CX+12,CY+18,outline*1.24);
  shade.addColorStop(0,"rgba(184,118,42,.45)");shade.addColorStop(.43,"rgba(94,48,18,.40)");shade.addColorStop(.72,"rgba(28,28,27,.48)");shade.addColorStop(1,"rgba(7,15,19,.92)");
  circle(ctx,CX,CY,outline,shade);
  const [backMesh,frontMesh]=bucketize(data.edges,ax,ay,az,"mesh");
  const [backGrid,frontGrid]=bucketize(meridians,ax,ay,az,"grid");
  drawBuckets(ctx,backGrid,"grid",false);drawBuckets(ctx,backMesh,"mesh",false);
  const transform=rotation(ax,ay,az);
  const nodes=data.nodes.map(n=>({...n,xy:project(transform(n.p))})).sort((a,b)=>a.xy.z-b.xy.z);
  drawNodes(ctx,nodes,false);
  // Translucent body with limb shading. Back coordinates are occluded by the shell.
  const surface=radial(ctx,CX+10,CY+6,outline,[[0,"rgba(21,16,10,.01)"],[.69,"rgba(22,18,15,.045)"],[.90,"rgba(12,18,21,.15)"],[1,"rgba(20,16,12,.48)"]]);
  circle(ctx,CX,CY,outline,surface);
  const rim=ctx.createLinearGradient(CX-outline,CY-outline,CX+outline,CY+outline);
  rim.addColorStop(0,"rgba(255,216,143,.88)");rim.addColorStop(.29,"rgba(239,164,63,.58)");rim.addColorStop(.62,"rgba(184,112,43,.29)");rim.addColorStop(1,"rgba(104,199,211,.30)");
  circle(ctx,CX,CY,outline,null,rim,1.15);
  // Luminous internal core sits behind the near hemisphere lattice.
  circle(ctx,CX,CY,63,radial(ctx,CX,CY,63,[[0,"rgba(255,220,128,.50)"],[.22,"rgba(255,175,61,.31)"],[.54,"rgba(226,117,33,.09)"],[1,"rgba(209,101,26,0)"]]));
  circle(ctx,CX,CY,24,radial(ctx,CX,CY,24,[[0,"rgba(255,249,213,1)"],[.17,"rgba(255,237,166,.96)"],[.42,"rgba(255,188,91,.84)"],[.73,"rgba(192,94,26,.44)"],[1,"rgba(198,102,42,.05)"]]));
  circle(ctx,CX,CY,18,null,"rgba(255,218,145,.54)",.9);
  ctx.setLineDash([12,5,2,6]);circle(ctx,CX,CY,34,null,"rgba(255,198,107,.38)",.8);
  ctx.setLineDash([3,6]);circle(ctx,CX,CY,43,null,"rgba(231,166,84,.28)",.75);ctx.setLineDash([]);
  drawBuckets(ctx,frontGrid,"grid",true);drawBuckets(ctx,frontMesh,"mesh",true);
  drawNodes(ctx,nodes,true);
  // Small travelling sparks follow actual geodesics; decorative, not live counters.
  for(let i=0;i<11;i++){
   const edge=data.edges[(i*21+7)%data.edges.length],phase=(t*(.065+(i%3)*.017)+i*.173)%1;
   const p=project(transform(mix(data.nodes[edge.a].p,data.nodes[edge.b].p,phase)));
   if(p.z<.02)continue;
   const blue=i%4===0;
   circle(ctx,p.x,p.y,3.4*p.scale,blue?"rgba(117,224,231,.12)":"rgba(255,186,82,.15)");
   circle(ctx,p.x,p.y,1.15*p.scale,blue?"rgba(210,255,253,.96)":"rgba(255,237,178,.92)");
  }
  drawBuckets(ctx,frontOrbit,"orbit",true);
  // Sparse visible orbit satellites put different apparent sizes at different depths.
  for(const [i,o] of orbits.entries()){
   const idx=Math.floor(((t*.034+i*.33)%1)*(o.p.length-1));
   const p=project(rotate(o.p[idx],.14,-t*.034,.05+t*.014));
   if(p.z>=-.16){const blue=o.cyan;circle(ctx,p.x,p.y,3.2*p.scale,blue?"rgba(110,222,231,.15)":"rgba(255,198,103,.19)");circle(ctx,p.x,p.y,1.65*p.scale,blue?"#c5f9fa":"#ffe1a4")}
  }
  if(state==="blocked"){circle(ctx,CX,CY,outline+3,null,"rgba(245,130,100,.32)",1)}
 }
 function attach(trigger){
  if(trigger.dataset.sphere3d==="mounted")return;
  const fallback=trigger.querySelector(".jo-sphere-svg");if(!fallback)return;
  const canvas=document.createElement("canvas");canvas.className="jo-sphere3d";canvas.setAttribute("aria-hidden","true");canvas.tabIndex=-1;
  const ctx=canvas.getContext("2d",{alpha:true});if(!ctx)return;
  trigger.dataset.sphere3d="mounted";fallback.before(canvas);trigger.classList.add("jo-3d-ready");
  const buddy=document.createElement("span");buddy.className="jo-friday-buddy";buddy.setAttribute("aria-hidden","true");
  const mini=document.createElement("span");mini.className="jo-friday-mini jarvis-mini-target is-friday";
  const caption=document.createElement("span");caption.className="jo-friday-label";caption.textContent="FRIDAY";
  buddy.append(mini,caption);trigger.append(buddy);
  let width=400,height=300,frame=0,previous=0,elapsed=0,seen=true,stopped=false;
  const media=global.matchMedia?.("(prefers-reduced-motion: reduce)");
  const section=trigger.closest(".jarvis-orbit");
  function size(){
   const b=canvas.getBoundingClientRect(),dpr=Math.min(1.75,global.devicePixelRatio||1),w=Math.max(1,Math.round(b.width*dpr)),h=Math.max(1,Math.round(b.height*dpr));
   if(w!==canvas.width||h!==canvas.height){canvas.width=w;canvas.height=h;}width=w;height=h;
  }
  function paint(t){
   const scale=Math.min(width/W,height/H);
   ctx.setTransform(1,0,0,1,0,0);ctx.clearRect(0,0,width,height);
   ctx.setTransform(scale,0,0,scale,(width-W*scale)/2,(height-H*scale)/2);
   render(ctx,t,section?.dataset?.coreState||"unknown");
  }
  function cancel(){if(frame)global.cancelAnimationFrame(frame);frame=0;previous=0;}
  function canRun(){return !stopped&&canvas.isConnected&&seen&&!document.hidden&&!media?.matches}
  function step(now){
   frame=0;if(!canRun()){previous=0;return;}
   if(!previous||now-previous>=33){
    if(previous)elapsed+=Math.min(.08,(now-previous)/1000);
    previous=now;paint(elapsed);
   }
   frame=global.requestAnimationFrame(step)
  }
  function refresh(){if(stopped||!canvas.isConnected)return;size();paint(elapsed);if(canRun()&&!frame){previous=0;frame=global.requestAnimationFrame(step)}else if(!canRun())cancel()}
  const intersection="IntersectionObserver" in global?new IntersectionObserver(entries=>{seen=entries[0]?.isIntersecting!==false;refresh()},{threshold:.01}):null;
  intersection?.observe(canvas);
  const resize="ResizeObserver" in global?new ResizeObserver(refresh):null;resize?.observe(canvas);
  function destroy(){if(stopped)return;stopped=true;cancel();intersection?.disconnect();resize?.disconnect();document.removeEventListener("visibilitychange",refresh);media?.removeEventListener?.("change",refresh);}
  document.addEventListener("visibilitychange",refresh);media?.addEventListener?.("change",refresh);
  trigger._jarvisSphereDestroy=destroy;
  refresh();
 }
 function miniBoot(){
  // One shared 3D render supplies every visible small identity mark.
  const off=document.createElement("canvas");off.width=W;off.height=H;const ctx=off.getContext("2d",{alpha:true});if(!ctx)return;
  const avatars=new Set();let frame=0,last=0,elapsed=0,scheduled=false;
  const media=global.matchMedia?.("(prefers-reduced-motion: reduce)");
  function visible(c){return c.isConnected&&c.getClientRects().length>0&&!document.hidden}
  function paint(){
   const active=[...avatars].filter(visible);if(!active.length)return;
   const full=document.querySelector(".jo-sphere3d");const use=full&&visible(full)&&full.width&&full.height;
   if(!use)render(ctx,elapsed,"ready");
   const source=use?full:off,scale=Math.min(source.width/W,source.height/H),x=(source.width-W*scale)/2+(CX-136)*scale,y=(source.height-H*scale)/2+(CY-136)*scale;
   for(const c of active){const box=c.getBoundingClientRect(),dpr=Math.min(global.devicePixelRatio||1,1.75),px=Math.max(1,Math.round(Math.min(box.width,box.height)*dpr));if(c.width!==px||c.height!==px)c.width=c.height=px;
    const g=c.getContext("2d");g.clearRect(0,0,px,px);g.drawImage(source,x,y,272*scale,272*scale,0,0,px,px);
   }
  }
  function step(now){frame=0;if(document.hidden||media?.matches)return;const current=[...avatars].some(visible);if(!current){last=0;return}if(!last||now-last>=84){if(last)elapsed+=Math.min(.15,(now-last)/1000);last=now;paint()}frame=global.requestAnimationFrame(step)}
  function scan(){scheduled=false;for(const c of avatars)if(!c.isConnected)avatars.delete(c);for(const target of document.querySelectorAll(".sidebar .brand .mark,.pc-avatar,.jarvis-mini-target")){if(target.dataset.jarvisMini==="mounted")continue;const c=document.createElement("canvas");c.className="jarvis-mini-core";c.setAttribute("aria-hidden","true");target.dataset.jarvisMini="mounted";target.append(c);avatars.add(c)}
   paint();if(!frame&&!media?.matches&&!document.hidden&&[...avatars].some(visible)){last=0;frame=global.requestAnimationFrame(step)}
  }
  function queueScan(){if(scheduled)return;scheduled=true;global.requestAnimationFrame(scan)}
  scan();const observer=new MutationObserver(queueScan);observer.observe(document.body,{childList:true,subtree:true});document.addEventListener("visibilitychange",()=>{if(document.hidden&&frame){global.cancelAnimationFrame(frame);frame=0;}else queueScan()});media?.addEventListener?.("change",()=>{if(media.matches&&frame){global.cancelAnimationFrame(frame);frame=0;}queueScan()});
 }

 // Startup is opt-in and consumes read-only topology. A partial/failed probe
 // never becomes "online"; the art is intentionally decorative.
 const bootNodes=[
  ["control","Control"],["gateway","Gateway"],["watch","Watch"],["telegram","Пятница · Telegram"],["qwen","Qwen · локально"],
  ["codex","Codex"],["gemini","Gemini · Antigravity"],["roles","Ролевой конвейер"],["quality","Независимый контроль"],
  ["dot","Dot"],["drive","Google Drive"],["sheets","Google Sheets"],["docs","Google Docs"],["chrome","Chrome CDP"],["freefall","Freefall"],["desktop-commander","Desktop Commander"],["efficiency","Эффективность"],["recovery-u","U · восстановление"],["dify","Dify · опционально"]
 ];
 const bootCore=["control","gateway","watch","telegram","qwen","roles"];
 function summarizeBoot(raw,now=Date.now()){
  const checked=typeof raw?.checked_at==="number"?(raw.checked_at>1e12?raw.checked_at:raw.checked_at*1000):Date.parse(raw?.checked_at);
  const fresh=Number.isFinite(checked)&&checked<=now+10000&&now-checked<=60000&&Array.isArray(raw?.nodes);
  const map=new Map(fresh?raw.nodes.filter(x=>x&&typeof x.id==="string").map(x=>[x.id,x]):[]);
  const classify=state=>state==="running"?"running":["online","connected"].includes(state)?"online":["ready","verified","ok"].includes(state)?"ready":["offline","not_connected","stopped","disabled","unconfigured","unavailable"].includes(state)?"offline":["blocked","failed","error"].includes(state)?"blocked":state==="optional"?"optional":["partial","degraded","waiting","configured","installed"].includes(state)?"partial":"unknown";
  const rows=bootNodes.map(([id,label])=>({id,label,state:classify((map.get(id)||(id==="desktop-commander"?map.get("dc"):null))?.state)}));
  const coreReady=bootCore.every(id=>{const state=rows.find(x=>x.id===id).state;return ["online","running"].includes(state)||(["control","roles","qwen"].includes(id)&&state==="ready")});
  const linkIds=[["control","Control Offline"],["gateway","Gateway"],["telegram","Telegram"],["watch","Watch"]];
  const edges=fresh&&Array.isArray(raw?.edges)?raw.edges:[];
  const links=linkIds.map(([id,label])=>({id,label,state:classify(edges.find(e=>e.from===id&&e.to==="qwen")?.state)}));
  const confirmed=raw?.link_proof?.current===true?raw.link_proof.routes:null;
  const keys={control:"offline",gateway:"gateway",telegram:"telegram",watch:"watch"};
  if(confirmed)for(const x of links)if(confirmed[keys[x.id]]==="passed")x.state="online";
  const routeProof=links.filter(x=>x.state==="online").length;
  const probesPending=!!raw?.health_checks?.pending;
  const allChecksReady=coreReady&&routeProof===4&&!!fresh&&!probesPending;
  return {fresh,checked:fresh?checked:null,rows,coreReady,allChecksReady,links,routeProof,probesPending,online:rows.filter(x=>x.state==="online").length,running:rows.filter(x=>x.state==="running").length,ready:rows.filter(x=>x.state==="ready").length,attention:rows.filter(x=>!["online","running","ready","optional"].includes(x.state)).length};
 }
 function drawAssembly(ctx,t,progress){
  const p=clamp(progress,0,1),settle=1-Math.pow(1-p,3),transform=rotation(.48,.68+t*.115,-.19+t*.016);
  ctx.clearRect(0,0,W,H);
  if(p>.55){ctx.globalAlpha=clamp((p-.55)/.45,0,1);render(ctx,t,"unknown");ctx.globalAlpha=1}
  if(p>=1)return;
  ctx.globalAlpha=1-p*p;
  const projected=data.nodes.map((n,i)=>{
   const a=project(transform(n.p)),theta=random(i+700)*TAU,dist=(1-settle)*(62+random(i*11+5)*120);
   return {x:a.x+Math.cos(theta+t*.25)*dist,y:a.y+Math.sin(theta+t*.25)*dist,z:a.z};
  });
  ctx.strokeStyle="rgba(255,187,97,.43)";ctx.lineWidth=.6;ctx.beginPath();
  for(const e of data.edges){if(random(e.a*100+e.b)>(p*.86+.13))continue;const a=projected[e.a],b=projected[e.b];line(ctx,a.x,a.y,b.x,b.y)}
  ctx.stroke();
  for(let i=0;i<projected.length;i++){const a=projected[i];circle(ctx,a.x,a.y,1.1+.8*random(i*11),i%9===0?"rgba(120,231,237,.8)":"rgba(255,207,124,.82)")}
  circle(ctx,CX,CY,14+94*p,null,"rgba(255,204,128,.55)",.9);ctx.globalAlpha=1;
 }
 function bootAnimation(){
  const url=new URL(location.href);
  if(url.searchParams.get("boot")!=="1"||(url.hash&&url.hash!=="#overview"))return;
  const el=(tag,cls,text)=>{const x=document.createElement(tag);if(cls)x.className=cls;if(text!==undefined)x.textContent=text;return x};
  const overlay=el("section","jarvis-boot"),oldFocus=document.activeElement;
  overlay.setAttribute("role","dialog");overlay.setAttribute("aria-modal","true");overlay.setAttribute("aria-label","Запуск JARVIS");
  const header=el("header","jb-header"),title=el("div","jb-title");
  title.append(el("p","jb-kicker","J.A.R.V.I.S.  /  INITIALIZATION"),el("h1","","Сборка системы"));
  const skip=el("button","jb-skip","Перейти к панели →");skip.type="button";header.append(title,skip);
  const stage=el("div","jb-stage"),visual=el("div","jb-visual"),sphere=el("canvas","jb-sphere"),fallback=el("div","jb-fallback","J.A.R.V.I.S.");
  sphere.width=800;sphere.height=600;sphere.setAttribute("aria-hidden","true");
  visual.append(sphere,fallback);const companion=el("div","jb-friday");companion.append(el("span","jb-friday-core"),el("small","","FRIDAY"));visual.append(companion);
  const state=el("div","jb-state","Проверяем реальные сервисы…"),meter=el("div","jb-track"),bar=el("div","jb-bar");
  state.setAttribute("role","status");meter.setAttribute("aria-hidden","true");meter.append(bar);visual.append(state,meter);
  const panel=el("section","jb-panel"),grid=el("div","jb-grid"),stamp=el("p","jb-stamp","Ожидание ответа Control");
  const linkStamp=el("p","jb-stamp","Связи Qwen: ожидаем проверки 0/4");linkStamp.setAttribute("role","status");
  panel.append(el("p","jb-kicker","LIVE  /  SERVICE CHECK"),el("h2","","Подключения"),grid,linkStamp,stamp);
  stage.append(visual,panel);overlay.append(header,stage,el("footer","jb-footer","Сфера — визуализация запуска. Статусы — проверка локальных сервисов; ограничения не скрыты."));
  document.body.append(overlay);document.body.classList.add("jarvis-boot-active");
  const inertNodes=[...document.body.children].filter(x=>x!==overlay&&["MAIN","ASIDE"].includes(x.tagName)).map(x=>[x,x.inert]);
  for(const [x] of inertNodes)x.inert=true;
  skip.focus({preventScroll:true});
  const media=global.matchMedia?.("(prefers-reduced-motion: reduce)"),ctx=sphere.getContext("2d");
  if(!ctx){sphere.hidden=true;fallback.hidden=false}else fallback.hidden=true;
  let model=summarizeBoot(null),done=false,closing=false,frame=0,lastPaint=0,request=null;
  const started=performance.now(),MIN=media?.matches?700:3200,MAX=25000,statusLabels={online:"В сети",running:"В работе",ready:"Готов локально",blocked:"Заблокирован",optional:"Не требуется",offline:"Не в сети",partial:"Ограничен / проверка",unknown:"Не подтверждён"};
  function update(){
   grid.replaceChildren();
   for(const r of model.rows){const row=el("div","jb-service "+r.state);row.append(el("i","jb-light"),el("span","",r.label),el("small","",statusLabels[r.state]));grid.append(row)}
   linkStamp.textContent="Связи Qwen: "+model.routeProof+"/4 подтверждено · "+model.links.map(x=>x.label+" "+(x.state==="online"?"✓":x.state==="blocked"?"!":"…")).join("  ·  ");
   companion.dataset.status=model.rows.find(x=>x.id==="telegram")?.state||"unknown";
   stamp.textContent=model.fresh?"Срез "+new Intl.DateTimeFormat("ru-RU",{hour:"2-digit",minute:"2-digit",second:"2-digit"}).format(model.checked)+" · "+model.online+" в сети · "+model.ready+" готово локально"+(model.running?" · "+model.running+" в работе":""):"Свежий срез не подтверждён";
  }
  function cleanup(){
   if(done)return;done=true;closing=false;global.cancelAnimationFrame(frame);clearInterval(pollTimer);clearInterval(tickTimer);clearTimeout(deadline);request?.abort();
   window.removeEventListener("hashchange",hashChanged);document.removeEventListener("keydown",key);
   overlay.remove();document.body.classList.remove("jarvis-boot-active");for(const [x,was] of inertNodes)x.inert=was;
   const current=new URL(location.href);current.searchParams.delete("boot");if(!current.hash)current.hash="overview";
   history.replaceState(history.state,"",current);if(oldFocus&&oldFocus!==document.body&&oldFocus.isConnected)oldFocus.focus({preventScroll:true});
  }
  function finish(skipAnimation=false){
   if(done||closing)return;closing=true;clearInterval(pollTimer);clearInterval(tickTimer);clearTimeout(deadline);request?.abort();
   if(skipAnimation||media?.matches){cleanup();return}
   state.textContent=model.allChecksReady?(model.attention?"Ядро готово · есть ограничения":"Ядро готово"):"Панель открывается · часть сервисов не подтверждена";
   bar.style.width="100%";
   const target=document.querySelector("#jarvis-orbit-home .jo-sphere3d"),a=sphere.getBoundingClientRect(),b=target?.getBoundingClientRect();
   if(b&&b.width>10&&b.top<innerHeight&&b.bottom>0&&sphere.animate&&!sphere.hidden){
    sphere.animate([{transform:"none"},{transform:"translate("+(b.left+b.width/2-a.left-a.width/2)+"px,"+(b.top+b.height/2-a.top-a.height/2)+"px) scale("+Math.min(b.width/a.width,b.height/a.height)+")"}],{duration:800,easing:"cubic-bezier(.32,.05,.15,1)",fill:"forwards"});
   }
   overlay.classList.add("jb-settle");setTimeout(cleanup,850);
  }
  function hashChanged(){if(location.hash&&location.hash!=="#overview")finish(true)}
  function key(e){if(e.key==="Escape"){e.preventDefault();finish(true)}else if(e.key==="Tab"){e.preventDefault();skip.focus()}}
  async function poll(){
   if(done||closing||request)return;
   const controller=new AbortController();request=controller;const timer=setTimeout(()=>controller.abort(),2800);
   try{const r=await fetch("/api/system/topology",{cache:"no-store",signal:controller.signal});if(!r.ok)throw Error();const raw=await r.json();if(!done&&!closing){model=summarizeBoot(raw);update()}}
   catch{if(!done&&!closing){model=summarizeBoot(null);update()}}
   finally{clearTimeout(timer);if(request===controller)request=null}
  }
  function tick(){
   if(done||closing)return;
   const elapsed=performance.now()-started;
   bar.style.width=Math.min(96,Math.round(elapsed/MAX*100))+"%";
   if(model.allChecksReady){state.textContent=model.attention?"Ядро готово · часть подключений ограничена":"Ядро готово";if(elapsed>=MIN)finish()}
   else state.textContent=model.fresh?(model.coreReady?"Проверяем реальные связи · "+model.routeProof+"/4 локальных маршрута":"Инициализация · проверяем обязательные сервисы"):"Ожидание свежего среза…";
  }
  function paint(now){
   if(done)return;const t=(now-started)/1000;
   if(!media?.matches&&now-lastPaint>38){lastPaint=now;if(ctx){ctx.setTransform(2,0,0,2,0,0);drawAssembly(ctx,t,clamp(t/2.3,0,1))}}
   frame=global.requestAnimationFrame(paint);
  }
  update();skip.onclick=()=>finish(true);window.addEventListener("hashchange",hashChanged);document.addEventListener("keydown",key);
  const pollTimer=setInterval(poll,2200),tickTimer=setInterval(tick,180),deadline=setTimeout(()=>finish(),MAX);
  if(media?.matches&&ctx){ctx.setTransform(2,0,0,2,0,0);render(ctx,0,"unknown")}else frame=global.requestAnimationFrame(paint);
  poll();
 }
 function boot(){
  bootAnimation();miniBoot();
  const host=document.getElementById("jarvis-orbit-home");if(!host)return;
  let old=null;
  function scan(){
   const trigger=host.querySelector(".jo-trigger");
   if(old&&!old.isConnected){old._jarvisSphereDestroy?.();old=null}
   if(trigger&&trigger!==old){attach(trigger);old=trigger;}
  }
  scan();const observer=new MutationObserver(scan);observer.observe(host,{subtree:true,childList:true});
 }
 const api={globe,rotate,project,norm,mix,ring,opacity,render,summarizeBoot,drawAssembly};
 if(typeof module==="object"&&module.exports)module.exports=api;
 if(typeof document!=="undefined"){
  if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",boot,{once:true});else boot();
 }
})(typeof window!=="undefined"?window:globalThis);
