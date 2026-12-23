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
