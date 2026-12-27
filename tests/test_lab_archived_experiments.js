const assert=require('node:assert/strict'),fs=require('fs');
const js=fs.readFileSync(__dirname+'/../lab/lab.js','utf8');
const data=JSON.parse(fs.readFileSync(__dirname+'/../lab/data/catalog.json','utf8'));
const code=js.slice(js.indexOf('  function catalogPanel('),js.indexOf('  for(const [id,info]'));
class Node {constructor(tag,text,cls){this.tag=tag;this.text=text;this.cls=cls;this.children=[];this.dataset={};this.open=false;}append(...nodes){this.children.push(...nodes)}get childElementCount(){return this.children.length}}
const roots=Object.fromEntries(['catalog-status','shared-catalog','nfl-catalog','ncaaf-catalog','ncaam-catalog'].map(k=>[k,new Node('root')]));
const el=(...args)=>new Node(...args),get=k=>roots[k],sports={nfl:{},ncaaf:{},ncaam:{}};
const detail=(title,child)=>{const n=el('details');n.append(el('summary',title),child);return n};
new Function('el','get','sports','stamp','url','detail','data',code+'\ncatalogPanel(data);')(el,get,sports,x=>x,x=>x,detail,data);
const allowedStage=new Set(['active','awaiting-validation','archive']);
const allowedCadence=new Set(['daily','weekly','each refresh','manual']);
const seen=new Set();
for(const {id,experiments} of [...data.sports,{id:'shared',experiments:data.shared_experiments}]){
 const root=roots[id+'-catalog'];
 for(const e of experiments){
  assert.ok(!seen.has(e.title),'Duplicate experiment title: '+e.title);seen.add(e.title);
  assert.ok(allowedStage.has(e.stage));assert.ok(allowedCadence.has(e.cadence));assert.ok(e.evidence_type);
  if(e.stage==='active')assert.ok(e.cadence!=='manual','Manual result cannot be active recurring research');
  if(e.stage==='awaiting-validation')assert.equal(e.cadence,'manual');
 }
 const active=experiments.filter(x=>x.stage==='active');
 const visible=root.children.filter(n=>n.cls==='grid').flatMap(n=>n.children);
 assert.equal(visible.length,active.length);
 for(const e of active)assert.ok(visible.some(n=>n.children[1].text===e.title));
 for(const [stage,title] of [['awaiting-validation','Candidates awaiting more evidence'],['archive','Past tests and decisions']]){
  const archived=experiments.filter(x=>x.stage===stage);
  const box=root.children.find(n=>n.tag==='details'&&n.children[0].text.startsWith(title));
  if(!archived.length){assert.equal(box,undefined);continue}
  assert.equal(box.open,false);assert.equal(box.children[0].text,title+' ('+archived.length+')');
  assert.equal(box.children[1].childElementCount,archived.length);
  for(const e of archived){
   const tile=box.children[1].children.find(n=>n.children[1].text===e.title);
   assert.ok(tile);assert.equal(tile.children[2].text,e.finding);
   if(e.source)assert.equal(tile.children.find(n=>n.tag==='a').href,e.source);
  }
 }
 console.log(id,active.length,'recurring; others collapsed');
}
assert.equal(data.shared_experiments.length,1);
assert.ok(seen.has('Dedicated win probability')&&seen.has('Pregame player absence and prior snap usage'));
assert.ok(roots['catalog-status'].textContent.includes('does not prove a new evaluation'));
