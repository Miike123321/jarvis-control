"use strict";
const assert = require("node:assert/strict");
const { describeState, safeLink, normalizeTopology } = require("./jarvis_orbit.js");

assert.deepEqual(describeState("online"),{kind:"ready",label:"Готов"});
assert.equal(describeState("running").kind,"running");
assert.equal(describeState("blocked").kind,"blocked");
assert.equal(describeState("optional").kind,"caution");
assert.equal(describeState("enabled").kind,"caution"); // configured is not a runtime success
assert.equal(describeState("cached").kind,"caution");
assert.equal(describeState("totally new status").kind,"unknown");
assert.equal(describeState({x:"online"}).kind,"unknown");
assert.equal(safeLink("#watch"),"#watch");
assert.equal(safeLink("/#gateway"),"/#gateway");
for(const value of ["javascript:alert(1)","https://example.com/#watch","//example.com/#watch","/api/commands","#a onclick=alert(1)","../#gateway"])
  assert.equal(safeLink(value),"");

const snapshot=normalizeTopology({
  checked_at:1700000000,
  nodes:[
    {id:"gateway",label:"Gateway",state:"online",evidence:"local",link:"/#gateway"},
    {id:"qwen",label:"Qwen",state:"running",evidence:["busy", "local","ignore"],link:"#watch"},
    {id:"gateway",label:"duplicate",state:"blocked"},
    {id:"bad ID",label:"excluded"},
    {id:"dify",label:"Dify",state:"offline",link:"https://example.com/"},
    {id:"unknown",label:"Unknown",state:"alien"}
  ],
  edges:[
    {from:"gateway",to:"qwen",kind:"local",label:"verified",state:"online"},
    {from:"gateway",to:"qwen",kind:"local",label:"verified",state:"online"},
    {from:"qwen",to:"nonexistent",state:"online"},
    {from:"dify",to:"dify",state:"online"}
  ],
  catalogs:[
    {provider:"codex",label:"ChatGPT",note:"configuration",items:[{name:"Plugin",kind:"MCP",state:"enabled"},{name:"Plugin",kind:"MCP",state:"enabled"}]},
    {provider:"gemini",label:"Gemini",note:"no MCP configuration",items:[]},
    {provider:"unknown",label:"Unknown provider",note:"missing catalog"},
  ]
});
assert.equal(snapshot.nodes.length,4);
assert.deepEqual(snapshot.counts,{ready:1,running:1,blocked:0,caution:0,offline:1,unknown:1});
assert.equal(snapshot.checkedAt,1700000000000);
assert.equal(snapshot.nodes[1].evidence,"busy · local");
assert.equal(snapshot.nodes[2].link,"");
assert.equal(snapshot.edges.length,1);
assert.equal(snapshot.edges[0].from,"gateway");
assert.equal(snapshot.catalogs.length,3);
assert.equal(snapshot.catalogs[0].items.length,1);
assert.equal(snapshot.catalogs[0].items[0].state,"caution");
assert.equal(snapshot.catalogs[1].available,true);
assert.equal(snapshot.catalogs[2].available,false);
assert.equal(normalizeTopology({nodes:[],checked_at:"nonsense"}).checkedAt,null);
assert.equal(normalizeTopology({nodes:[]}).catalogsKnown,false);
assert.equal(normalizeTopology({nodes:[]}).edgesKnown,false);
assert.equal(normalizeTopology({nodes:"no"}),null);
assert.equal(normalizeTopology(null),null);

let v=normalizeTopology({nodes:Array.from({length:161},(_,i)=>({id:"m"+i,label:"Module "+i,state:"online"}))});
assert.equal(v.nodes.length,160);assert.equal(v.truncated,true);
console.log("JARVIS topology HUD tests: PASS");
