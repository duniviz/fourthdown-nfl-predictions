const assert=require('node:assert/strict'),fs=require('fs');
const js=fs.readFileSync(__dirname+'/../lab/lab.js','utf8');
const data=JSON.parse(fs.readFileSync(__dirname+'/../lab/data/catalog.json','utf8'));
const code=js.slice(js.indexOf('  function catalogPanel('),js.indexOf('  for(const [id,info]'));
class Node {constructor(tag,text,cls){this.tag=tag;this.text=text;this.cls=cls;this.children=[];this.dataset={};this.open=false;}append(...nodes){this.children.push(...nodes)}get childElementCount(){return this.children.length}}
const roots=Object.fromEntries(['catalog-status','nfl-catalog','ncaaf-catalog','ncaam-catalog'].map(k=>[k,new Node('root')]));
const el=(...args)=>new Node(...args),get=k=>roots[k],sports={nfl:{},ncaaf:{},ncaam:{}};
const detail=(title,child)=>{const n=el('details');n.append(el('summary',title),child);return n};
new Function('el','get','sports','stamp','url','detail','data',code+'\ncatalogPanel(data);')(el,get,sports,x=>x,x=>x,detail,data);
for(const {id,experiments} of data.sports){
 const root=roots[id+'-catalog'];
 const arch=root.children.find(n=>n.tag==='details');
 const expected=experiments.filter(x=>x.status==='not promoted');
 assert.equal(arch.open,false);assert.equal(arch.children[0].text,'Archived experiments ('+expected.length+')');
 assert.equal(arch.children[1].childElementCount,expected.length);
 const active=root.children.filter(n=>n.cls==='grid').at(-1);
 assert.equal(active.childElementCount,experiments.length-expected.length);
 assert.ok(active.children.every(n=>n.children[0].dataset.status!=='not promoted'));
 for(const item of expected){
  const tile=arch.children[1].children.find(n=>n.children[1].text===item.title);
  assert.ok(tile);assert.equal(tile.children[2].text,item.finding);
  if(item.source)assert.equal(tile.children.find(n=>n.tag==='a').href,item.source)
 }
 console.log(id,active.childElementCount,'visible',expected.length,'archived');
}
