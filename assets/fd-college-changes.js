/* Read-only comparisons of genuine saved college quotes and pregame model observations. */
(function(root){
"use strict";
const finite=n=>typeof n==="number"&&Number.isFinite(n);
const date=n=>new Date(n).toLocaleString("en-US",{timeZone:"America/Chicago",month:"short",day:"numeric",hour:"numeric",minute:"2-digit",timeZoneName:"short"});
const models=["regular","ml"];
const exactQuote=(q,event,kick,now)=>{const quoted=Date.parse(q?.quoted),observed=Date.parse(q?.observed);return q?.event_id===event&&Number.isFinite(quoted)&&Number.isFinite(observed)&&quoted<=observed&&observed-quoted<=7200000&&observed<kick&&observed<=now;};
const pair=p=>Array.isArray(p)&&p.length===2&&p.every(finite)&&p[1]>=Math.abs(p[0]);
const fmt=n=>String(Math.round(n*10)/10);
const spread=n=>n===0?"PK":(n>0?"+":"")+fmt(n);
const margin=(g,n)=>n===0?"Even":(n>0?g.home:g.away)+" by "+fmt(Math.abs(n));
function compare(g,record,generatedAt,now=Date.now()){
 const result={lines:[],forecasts:[]},kick=Date.parse(g?.kickoff),lines=g?.lines,event=lines?.event_id,obs=Date.parse(lines?.observed_at);
 if(!record||!Number.isFinite(kick)||Date.parse(record.kickoff)!==kick||typeof event!=="string"||!event||
  lines.source!=="DraftKings via ParlayAPI"||g.display_lines?.display_only||!Number.isFinite(obs)||obs>=kick||obs>now)return result;
 const archived=Object.values(record.markets||{});
 for(const [key,field,label] of [["spread","home_spread","DraftKings spread · "+g.home],["total","total","DraftKings game total"]]){
   const q={event_id:event,observed:lines.observed_at,quoted:lines[field+"_updated_at"]};
   const value=lines[field];if(!finite(value)||!exactQuote(q,event,kick,now))continue;
   const prior=[record.early?.[key],record.markets?.[key]?.quote].filter(x=>exactQuote(x,event,kick,now)&&Date.parse(x.observed)<obs&&Array.isArray(x.values)&&x.values.length===1&&finite(x.values[0])).sort((a,b)=>Date.parse(a.observed)-Date.parse(b.observed)).pop();
   if(prior)result.lines.push({label,old:key==="spread"?spread(prior.values[0]):fmt(prior.values[0]),current:key==="spread"?spread(value):fmt(value),oldAt:prior.observed,currentAt:lines.observed_at});
 }
 const currentAt=Date.parse(g.locked_at||generatedAt);
 if(!Number.isFinite(currentAt)||currentAt>=kick||currentAt>now)return result;
 for(const key of models){
  const current=g[key];if(!finite(current?.home_margin)||!finite(current?.total)||current.total<Math.abs(current.home_margin))continue;
  const currentVariant=g.ml_variant??null, currentRegular=g.regular_input?.source??null;
  const prior=archived.filter(r=>{
    const captured=Date.parse(r?.captured);
    return exactQuote(r?.quote,event,kick,now)&&Number.isFinite(captured)&&Date.parse(r.quote.observed)<=captured&&captured<currentAt&&pair(r.models?.[key])&&
      (key==="ml"?(r.variant??null)===currentVariant:(r.regular_input?.source??null)===currentRegular);
  }).sort((a,b)=>Date.parse(a.captured)-Date.parse(b.captured)).pop();
  if(!prior)continue;
  const [m,t]=prior.models[key],c=[current.home_margin,current.total];
  const score=(mm,tt)=>g.away+" "+fmt((tt-mm)/2)+" · "+g.home+" "+fmt((tt+mm)/2);
  result.forecasts.push({model:key==="regular"?"Our model":"ML",oldAt:prior.captured,currentAt:new Date(currentAt).toISOString(),score:[score(m,t),score(...c)],margin:[margin(g,m),margin(g,c[0])],total:[fmt(t),fmt(c[1])]});
 }
 return result;
}
const api={compare};
if(typeof module==="object"&&module.exports)module.exports=api;
root.FDCollegeBoardChanges=api;
if(typeof document==="undefined")return;
const mk=(tag,text)=>{const node=document.createElement(tag);if(text!==undefined)node.textContent=text;return node;};
function install(games,options){
 const grid=document.getElementById(options.target), season=String(options.season),league=options.sport;
 if(!grid||!/^\d{4}$/.test(season)||!["college-football","college-basketball"].includes(league))return;
 const byId=new Map(games.map(g=>[String(g.id),g]));
 let request;
 const path="research/ncaa/live/"+league+"/"+season+".json";
 const read=url=>fetch(url,{cache:"no-store"}).then(r=>{if(!r.ok)throw Error(r.status);return r.json();});
 const load=()=>request??=(location.hostname==="duniviz.github.io"?read("https://raw.githubusercontent.com/duniviz/fourthdown-nfl-predictions/main/"+path).catch(()=>read(path)):read(path)).then(x=>x&&String(x.season)===season&&typeof x.records==="object"?x.records:null).catch(()=>null);
 const add=(parent,label,a,b)=>{const text=mk("p");text.append(mk("strong",label+": "),mk("span",a+" → "+b));parent.append(text);};
 grid.addEventListener("toggle",event=>{
   const card=event.target;
   if(!card.matches?.("details.college-matchup[data-game-id]")||!card.open||card.querySelector(".fd-college-changes"))return;
   const g=byId.get(card.getAttribute("data-game-id"));if(!g)return;
   const fold=mk("details");fold.className="fd-college-changes";
   fold.append(mk("summary","What changed"));const body=mk("div");body.className="fd-college-changes-body";fold.append(body);
   let loaded=false;
   fold.addEventListener("toggle",async()=>{
    if(!fold.open||loaded)return;loaded=true;body.replaceChildren(mk("p","Checking saved pregame snapshots…"));
    const records=await load(),record=records?.[String(g.id)],v=compare(g,record,options.generatedAt);
    body.replaceChildren();
    if(!v.forecasts.length)body.append(mk("p","No comparable earlier model forecast is saved for this matchup."));
    for(const x of v.forecasts){body.append(mk("h4",x.model),mk("small",date(x.oldAt)+" → "+date(x.currentAt)+" · Central Time"));add(body,"Model score",...x.score);add(body,"Margin",...x.margin);add(body,"Total",...x.total);}
    if(v.forecasts.length)body.append(mk("small","Underlying model points, not a whole-number example score."));
    body.append(mk("h4","Observed DraftKings line movement"));
    if(!v.lines.length)body.append(mk("p","No matching earlier verified quote is saved for this matchup."));
    for(const x of v.lines){add(body,x.label,x.old,x.current);body.append(mk("small",date(x.oldAt)+" → "+date(x.currentAt)+" · Central Time"));}
    body.append(mk("p","Earlier starter and injury statuses are not retained for a comparable change. A forecast and a market move can occur together without one causing the other."));
   });
   card.querySelector(".college-matchup-panel")?.append(fold);
 },true);
}
api.mount=install;
})(typeof globalThis!=="undefined"?globalThis:this);
