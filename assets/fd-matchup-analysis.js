/* Original FourthDown pregame preview; output is derived only from supplied verified model inputs. */
(function(root,factory){if(typeof module==="object"&&module.exports)module.exports=factory();else root.FDMatchupAnalysis=factory();})(typeof globalThis!=="undefined"?globalThis:this,function(){
"use strict";
const esc=v=>String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const finite=x=>typeof x==="number"&&Number.isFinite(x);
const fmt=(v,n=1)=>v.toFixed(n);
const positive=x=>finite(x)&&x>=0;
const teams={ARI:"Cardinals",ATL:"Falcons",BAL:"Ravens",BUF:"Bills",CAR:"Panthers",CHI:"Bears",CIN:"Bengals",CLE:"Browns",DAL:"Cowboys",DEN:"Broncos",DET:"Lions",GB:"Packers",HOU:"Texans",IND:"Colts",JAC:"Jaguars",JAX:"Jaguars",KC:"Chiefs",LA:"Rams",LAR:"Rams",LAC:"Chargers",LV:"Raiders",MIA:"Dolphins",MIN:"Vikings",NE:"Patriots",NO:"Saints",NYG:"Giants",NYJ:"Jets",PHI:"Eagles",PIT:"Steelers",SEA:"Seahawks",SF:"49ers",TB:"Buccaneers",TEN:"Titans",WSH:"Commanders",WAS:"Commanders"};
const canon=x=>({JAC:"JAX",LA:"LAR",WSH:"WAS"})[String(x||"").toUpperCase()]||String(x||"").toUpperCase();
const name=x=>teams[String(x||"").toUpperCase()]||String(x||"Team");
function winnerChance(sim,model){
 const n=sim?.draws,c=sim?.models?.[model]?.winner;
 if(n!==10000||!c||![c.home,c.away,c.push??0].every(x=>Number.isInteger(x)&&x>=0)||c.home+c.away+(c.push??0)!==n)return null;
 return {home:fmt(c.home/n*100)+"%",away:fmt(c.away/n*100)+"%",tie:c.push?fmt(c.push/n*100)+"%":null};
}
function nflFacts(p){
 if(!p)return [];
 const a=p?.analysis?.away,h=p?.analysis?.home,home=name(p?.home),away=name(p?.away),facts=[];
 const identity=(x,team)=>!x?.team||canon(x.team)===canon(team);
 if(!identity(a,p.away)||!identity(h,p.home))return [];
 const recap=(x,n)=>{const r=x?.recent_form;if(!Number.isInteger(r?.games)||r.games<1||!Number.isInteger(r.wins)||r.wins<0||r.wins>r.games)return null;return n+" won "+r.wins+" of the last "+r.games+(positive(r.avg_points_for)&&positive(r.avg_points_against)?" (averaged "+fmt(r.avg_points_for)+" scored and "+fmt(r.avg_points_against)+" allowed)":"");};
 const rec=[recap(a,away),recap(h,home)].filter(Boolean);if(rec.length)facts.push({label:"Recent form",text:rec.join("; ")+". These are completed games."});
 const points=p.analysis?.matchup_metrics?.find(x=>x.label==="Points / game");
 const side=(team,opponent,off,def)=>positive(off?.value)&&positive(def?.value)?team+" average "+fmt(off.value)+" points a game; "+opponent+" allow "+fmt(def.value):null;
 const scoring=[side(away,home,points?.away_offense,points?.home_defense),side(home,away,points?.home_offense,points?.away_defense)].filter(Boolean);
 if(scoring.length)facts.push({label:"Scoring matchup",text:scoring.join(". ")+".",source:"Season to date, prior games"});
 const pair=(team,opponent,off,def)=>Number.isInteger(off)&&off>0&&Number.isInteger(def)&&def>0?team+" rank #"+off+" on offense; "+opponent+" rank #"+def+" on defense":null;
 const ranks=[pair(away,home,a?.offense_rank,h?.defense_rank),pair(home,away,h?.offense_rank,a?.defense_rank)].filter(Boolean);
 if(ranks.length)facts.push({label:"Team efficiency",text:ranks.join(". ")+".",source:"FourthDown model efficiency ranks"});
 const red=p.analysis?.matchup_metrics?.find(x=>x.label==="Red-zone TD rate");
 const redside=(team,opponent,off,def)=>positive(off?.value)&&off.value<=100&&positive(def?.value)&&def.value<=100&&Number.isInteger(off.rank)&&Number.isInteger(def.rank)&&off.rank<=8&&def.rank<=8?team+" score touchdowns on "+fmt(off.value)+"% of red-zone trips; "+opponent+" allow them on "+fmt(def.value)+"%.":null;
 const reds=[redside(away,home,red?.away_offense,red?.home_defense),redside(home,away,red?.home_offense,red?.away_defense)].filter(Boolean);
 if(reds.length)facts.push({label:"Red-zone matchup",text:reds.join(" ")});
 return facts.slice(0,4);
}
function collegeFacts(g,sport){
 const a=g?.advanced?.away,h=g?.advanced?.home,away=String(g?.away||"Away"),home=String(g?.home||"Home"),facts=[];
 if(sport==="ncaaf"){
   const ok=x=>x?.available===true;
   const success=(team,opp,off,def)=>ok(off)&&ok(def)&&finite(off.off_success)&&off.off_success>=0&&off.off_success<=1&&finite(def.def_success)&&def.def_success>=0&&def.def_success<=1?
      team+" succeeds on "+fmt(off.off_success*100)+"% of offensive plays; "+opp+" allows successful plays on "+fmt(def.def_success*100)+"%":null;
   const s=[success(away,home,a,h),success(home,away,h,a)].filter(Boolean);
   if(s.length)facts.push({label:"Moving the ball",text:s.join(". ")+".",source:"Available pregame play-by-play metrics"});
   const value=(team,opp,off,def)=>ok(off)&&ok(def)&&finite(off.off_epa)&&finite(def.def_epa)?team+" averages "+fmt(off.off_epa,2)+" expected points added per play; "+opp+" allows "+fmt(def.def_epa,2):null;
   const v=[value(away,home,a,h),value(home,away,h,a)].filter(Boolean);
   if(v.length)facts.push({label:"Offense vs. defense",text:v.join(". ")+".",source:"EPA/play from prior games; higher offensive and lower defensive-allowed values are better"});
 }else if(sport==="ncaam"){
   const ok=x=>Number.isInteger(x?.games)&&x.games>0;
   const efficiency=(team,opp,off,def)=>ok(off)&&ok(def)&&positive(off.off_efficiency)&&positive(def.def_efficiency)?team+" scores "+fmt(off.off_efficiency)+" points per 100 possessions; "+opp+" allows "+fmt(def.def_efficiency):null;
   const v=[efficiency(away,home,a,h),efficiency(home,away,h,a)].filter(Boolean);
   if(v.length)facts.push({label:"Scoring efficiency",text:v.join(". ")+".",source:"Prior completed games"});
   const pace=(team,x)=>ok(x)&&positive(x.pace)?team+" averages "+fmt(x.pace)+" possessions per game":null;
   const pcs=[pace(away,a),pace(home,h)].filter(Boolean);
   if(pcs.length)facts.push({label:"Tempo",text:pcs.join("; ")+".",source:"Recent sample"});
   const shoot=(team,x)=>ok(x)&&positive(x.efg_pct)&&x.efg_pct<=100?team+" has "+fmt(x.efg_pct)+"% effective field-goal percentage":null;
   const shots=[shoot(away,a),shoot(home,h)].filter(Boolean);
   if(shots.length)facts.push({label:"Shooting",text:shots.join("; ")+".",source:"Accounts for the extra point from three-pointers"});
 }
 return facts;
}
function analysisHtml(facts,options={}){
 const rows=(facts||[]).map(f=>'<article class="fd-preview-analysis-item"><strong>'+esc(f.label)+'</strong><p>'+esc(f.text)+'</p>'+(f.source?'<small>'+esc(f.source)+'</small>':'')+'</article>').join("");
 return '<details class="fd-preview-analysis"'+(options.open?' open':'')+'><summary>Matchup Analysis</summary><div class="fd-preview-analysis-body">'+(rows||'<p>Comparable pregame team statistics are unavailable for this matchup.</p>')+'<p class="fd-preview-analysis-note">Context from available pregame team data; these statistics do not independently explain a model’s prediction or guarantee a result.</p></div></details>';
}
function selectLine(p,odds,history,now=Date.now()){
 const kick=Date.parse(p?.kickoff_utc);if(!Number.isFinite(kick))return null;
 const rows=[];
 for(const [key,a] of Object.entries(history?.games||{})){
  const [away,home,date]=key.split("|");
  if(Date.parse(date)===kick&&canon(away)===canon(p.away)&&canon(home)===canon(p.home)&&Array.isArray(a))rows.push(...a);
 }
 if(odds?.bookmaker==="draftkings")for(const q of odds.games||[]){
  if(q.bookmaker==="draftkings"&&Date.parse(q.commence_time)===kick&&canon(q.away)===canon(p.away)&&canon(q.home)===canon(p.home))
    rows.push({...q,captured_at_utc:q.observed_at_utc});
 }
 const stamp=(q,key)=>q[key+"_last_verified_at_utc"]||q.updated_at_utc||q.captured_at_utc;
 const valid=(q,key)=>{const capture=Date.parse(q.captured_at_utc),checked=Date.parse(stamp(q,key));return finite(q[key])&&Number.isFinite(capture)&&capture<kick&&capture<=now&&Number.isFinite(checked)&&checked<=capture&&checked<kick;};
 const priceValid=(q,key)=>valid(q,key)&&Number.isInteger(q[key])&&Math.abs(q[key])>=100;
 const latest={};
 for(const field of ["home_spread","total"]){
  const matches=rows.filter(q=>valid(q,field)).sort((a,b)=>Date.parse(stamp(b,field))-Date.parse(stamp(a,field)));
  const q=matches[0];if(!q)continue;
  latest[field]=q[field];latest[field+"_verified_at"]=stamp(q,field);
  for(const key of field==="home_spread"?["home_spread_price","away_spread_price"]:["over_price","under_price"]){
    const price=matches.find(x=>x[field]===q[field]&&Date.parse(stamp(x,field))===Date.parse(stamp(q,field))&&Date.parse(x.captured_at_utc)===Date.parse(q.captured_at_utc)&&priceValid(x,key)&&Date.parse(stamp(x,key))===Date.parse(stamp(q,field)));
    if(price)latest[key]=price[key];
  }
 }
 const ml=rows.filter(q=>priceValid(q,"home_moneyline_price")&&priceValid(q,"away_moneyline_price")&&Date.parse(stamp(q,"home_moneyline_price"))===Date.parse(stamp(q,"away_moneyline_price"))).sort((a,b)=>Date.parse(stamp(b,"home_moneyline_price"))-Date.parse(stamp(a,"home_moneyline_price")))[0];
 if(ml){latest.home_moneyline_price=ml.home_moneyline_price;latest.away_moneyline_price=ml.away_moneyline_price;latest.moneyline_verified_at=stamp(ml,"home_moneyline_price");}
 return Object.keys(latest).length?latest:null;
}
function scoreBand(g,examples,sim,options={}){
 const label=options.label||"Score Prediction";
 const logo=side=>{const id=canon(g[side]);return teams[id]?'<img alt="" width="30" height="30" loading="lazy" src="https://a.espncdn.com/i/teamlogos/nfl/500/'+esc(id.toLowerCase())+'.png">':'';};
 const panels=[["regular","Our Model"],["ml","ML"]].map(([key,title])=>{
   const e=examples?.[key],valid=Number.isInteger(e?.home)&&e.home>=0&&Number.isInteger(e?.away)&&e.away>=0,chance=winnerChance(sim,key);
   return '<section class="fd-prediction-model is-'+key+'"><strong class="fd-prediction-model-title">'+title+'</strong>'+["away","home"].map(side=>'<div class="fd-prediction-team">'+logo(side)+'<span>'+esc(name(g[side]))+'<small>'+esc(g[side])+'</small></span><b>'+esc(valid?e[side]:"—")+'</b>'+(chance?'<small class="fd-prediction-chance">'+chance[side]+' win</small>':'')+'</div>').join("")+
   (finite(options.totals?.[key])?'<small class="fd-prediction-tie">Model total: '+fmt(options.totals[key])+' points</small>':'')+(chance?.tie?'<small class="fd-prediction-tie">Tie: '+chance.tie+'</small>':'')+
   (!valid?'<small class="fd-prediction-tie">No matching whole-number score available.</small>':'')+'</section>';
 }).join("");
 return '<div class="fd-prediction-band" aria-label="'+esc(label)+'"><h3>'+esc(label)+'</h3><div class="fd-prediction-grid">'+panels+'</div><p>Whole-number score examples and simulated win chances, where available. Estimates, not guaranteed outcomes.</p></div>';
}
return {winnerChance,nflFacts,collegeFacts,analysisHtml,scoreBand,selectLine};
});