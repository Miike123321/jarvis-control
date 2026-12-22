const assert=require("node:assert/strict"), {model,safeLink,TABS}=require("./project_workspace_ui.js");
const p={id:"demo",name:"Synthetic",passport:"https://docs.google.com/document/d/demo",owner:"Example",status:"Active"};
const d={checklist:[{text:"Flow",url:"https://miro.com/app/board/demo"},{text:"Slides",url:"https://docs.google.com/presentation/d/demo"},{text:"Stage",url:"https://trello.com/c/demo"},{text:"Source",url:"https://t.me/c/123/45"},{text:"Unsafe",url:"javascript:alert(1)"},{text:"Duplicate",url:p.passport}],waiting:[{status:"open",what:"Need reply"},{status:"closed",what:"Done"}]};
const m=model(p,d,{},"test-source");
assert.equal(TABS.length,8);assert.equal(m.sections.requirements.length,1);assert.equal(m.sections.diagrams.length,1);assert.equal(m.sections.presentations.length,1);assert.equal(m.sections.roadmap.length,1);assert.equal(m.sections.communications.length,1);assert.equal(m.waiting.length,1);
assert.equal(safeLink("https://user:pass@example.test"),null);assert.equal(safeLink("javascript:x"),null);assert.equal(model({}).sections.requirements.length,0);
console.log("Workspace model: 10 assertions passed");
