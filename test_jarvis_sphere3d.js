"use strict";
const assert=require("node:assert/strict"),m=require("./jarvis_sphere3d.js");
const g=m.globe();
assert(g.nodes.length>=100&&g.nodes.length<=200);
assert(g.edges.length>g.nodes.length&&g.edges.length<600);
for(const node of g.nodes)assert(Math.abs(Math.hypot(...node.p)-1)<1e-9);
for(const edge of g.edges)for(const p of edge.path)assert(Math.abs(Math.hypot(...p)-1)<1e-9);
assert.deepEqual(m.globe(),g);
const p=[.7,-.2,Math.sqrt(.47)],a=m.rotate(p,.1,.2,.3),b=m.rotate(p,.1,1.2,.3);
assert(Math.abs(Math.hypot(...a)-Math.hypot(...p))<1e-9);
assert.notDeepEqual(a,b);
assert(m.project([.2,0,1]).scale>m.project([.2,0,-1]).scale);
assert(m.opacity(.8)>m.opacity(-.8));
assert.equal(m.ring(1,0,0,0,0,12).length,13);
const commands=[];
const ctx=new Proxy({createRadialGradient:()=>({addColorStop(){}}),createLinearGradient:()=>({addColorStop(){}})},{
 get(o,k){if(k in o)return o[k];return(...args)=>{if(k==="moveTo"||k==="lineTo"||k==="arc")commands.push([k,...args])}},
 set(o,k,v){o[k]=v;return true}
});
m.render(ctx,0,"online");assert(commands.length>800);const before=commands.slice();
commands.length=0;m.render(ctx,1.5,"running");assert.notDeepEqual(before,commands);
for(const [_,...values] of commands)assert(values.every(Number.isFinite));
console.log("3D geometry, perspective/depth, stable topology, changed time projection, finite canvas coordinates: PASS");
const now=Date.now(),nodes=["control","gateway","watch","telegram","qwen","roles"].map(id=>({id,state:"online"}));
const ok=m.summarizeBoot({checked_at:now,nodes},now);
assert(ok.coreReady&&ok.fresh&&ok.online===6&&ok.attention>0);
assert(!ok.allChecksReady);
const edges=["control","gateway","telegram","watch"].map(from=>({from,to:"qwen",state:"online"}));
assert(m.summarizeBoot({checked_at:now,nodes,edges,health_checks:{pending:false}},now).allChecksReady);
assert(!m.summarizeBoot({checked_at:now,nodes,edges,health_checks:{pending:true}},now).allChecksReady);
assert(!m.summarizeBoot({checked_at:now,nodes,edges:edges.slice(0,3)},now).allChecksReady);

assert(!m.summarizeBoot({checked_at:now-61000,nodes},now).coreReady);
assert(!m.summarizeBoot({checked_at:now,nodes:nodes.map(n=>n.id==="gateway"?{...n,state:"ready"}:n)},now).coreReady);
assert(m.summarizeBoot({checked_at:now,nodes:[...nodes,{id:"dc",state:"ready"}]},now).rows.find(x=>x.id==="desktop-commander").state==="ready");
assert(m.summarizeBoot(null,now).rows.every(x=>x.state==="unknown"));
commands.length=0;m.drawAssembly(ctx,0,.2);assert(commands.length>0);for(const [_,...values] of commands)assert(values.every(Number.isFinite));
console.log("Startup topology freshness, core gate, DC alias, local-ready distinction, unknown states, assembly geometry: PASS");
