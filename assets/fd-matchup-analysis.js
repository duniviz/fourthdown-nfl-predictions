/* Original FourthDown pregame preview; output is derived only from supplied verified model inputs. */
(function(root,factory){if(typeof module==="object"&&module.exports)module.exports=factory();else root.FDMatchupAnalysis=factory();})(typeof globalThis!=="undefined"?globalThis:this,function(){
"use strict";
const esc=v=>String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const finite=x=>typeof x==="number"&&Number.isFinite(x);
const fmt=(v,n=1)=>v.toFixed(n);
const positive=x=>finite(x)&&x>=0;
const teams={ARI:"Cardinals",ATL:"Falcons",BAL:"Ravens",BUF:"Bills",CAR:"Panthers",CHI:"Bears",CIN:"Bengals",CLE:"Browns",DAL:"Cowboys",DEN:"Broncos",DET:"Lions",GB:"Packers",HOU:"Texans",IND:"Colts",JAC:"Jaguars",JAX:"Jaguars",KC:"Chiefs",LA:"Rams",LAR:"Rams",LAC:"Chargers",LV:"Raiders",MIA:"Dolphins",MIN:"Vikings",NE:"Patriots",NO:"Saints",NYG:"Giants",NYJ:"Jets",PHI:"Eagles",PIT:"Steelers",SEA:"Seahawks",SF:"49ers",TB:"Buccaneers",TEN:"Titans",WSH:"Commanders",WAS:"Commanders"};
const possessive=x=>x.endsWith('s')?x+"'":x+"'s";
const canon=x=>({JAC:"JAX",LA:"LAR",WSH:"WAS"})[String(x||"").toUpperCase()]||String(x||"").toUpperCase();
const name=x=>teams[String(x||"").toUpperCase()]||String(x||"Team");
function winnerChance(sim,model){
 const n=sim?.draws,c=sim?.models?.[model]?.winner;
 if(n!==10000||!c||![c.home,c.away,c.push??0].every(x=>Number.isInteger(x)&&x>=0)||c.home+c.away+(c.push??0)!==n)return null;
 const e=sim?.models?.[model]?.winner_estimate;
 if(e?.method==="nfl-ot-winner-v1"&&[e.home,e.away,e.tie].every(x=>finite(x)&&x>=0&&x<=1)&&Math.abs(e.home+e.away+e.tie-1)<1e-9)
  return {home:fmt(e.home*100)+"%",away:fmt(e.away*100)+"%",tie:fmt(e.tie*100)+"%",adjusted:true};
 return {home:fmt(c.home/n*100)+"%",away:fmt(c.away/n*100)+"%",tie:c.push?fmt(c.push/n*100)+"%":null};
}
// Keep observations and matchup hypotheses separate. All ranks and values come from completed prior games.
function scoringOutlook(regular,ml,line){
 if(!finite(regular)&&!finite(ml))return null;
 const parts=[finite(regular)?"Our Model "+fmt(regular):null,finite(ml)?"ML "+fmt(ml):null].filter(Boolean);
 const total=finite(line?.total)&&line.total>0?line.total:null;
 if(total===null)return null;
 const diffs=[regular,ml].filter(finite).map(x=>x-total);
 const agrees=diffs.length===2&&diffs.every(x=>x>=1)?" Both project more scoring than the line.":diffs.length===2&&diffs.every(x=>x<=-1)?" Both project less scoring than the line.":diffs.length===2&&diffs[0]*diffs[1]<0?" The models disagree on the total.":"";
 return {label:"Scoring outlook vs. DraftKings",text:parts.join(" and ")+" points against a "+fmt(total)+" total."+agrees,source:"Point forecasts, not simulated hit rates"};
}
function availability(p,options={}){
 const kick=Date.parse(p.kickoff_utc),now=options.now??Date.now(),valid=t=>Number.isFinite(Date.parse(t))&&Date.parse(t)<=now&&Date.parse(t)<kick;
 if(!(now<kick))return null;
 const qb=[],injured=[];
 for(const side of ["away","home"]){
   const team=canon(p[side]), label=name(team);
   const report=options.injuries,at=report?.generated_at_utc,teamReport=Object.entries(report?.teams||{}).find(([t])=>canon(t)===team)?.[1];
   const players=valid(at)&&teamReport?.status==="retrieved"&&Array.isArray(teamReport.players)?teamReport.players:[];
   const matches=(options.starters?.starters||[]).filter(x=>x.game_id===p.game_id&&canon(x.team)===team&&x.position==="QB"&&typeof x.player==="string"&&((x.status==="confirmed"&&valid(x.confirmed_at_utc))||(x.status==="projected"&&x.depth_rank===1&&valid(x.observed_at_utc))));
   matches.sort((a,b)=>(b.status==="confirmed")-(a.status==="confirmed")||Date.parse(b.confirmed_at_utc||b.observed_at_utc)-Date.parse(a.confirmed_at_utc||a.observed_at_utc));
   const q=matches[0];
   if(q){const conflict=players.find(x=>x.player===q.player&&/^(out|doubtful|injured reserve)$/i.test(x.status||""));qb.push(label+": "+q.player+" ("+(conflict?"listed "+conflict.status+"; starter uncertain":q.status==="confirmed"?"confirmed":"projected QB")+", "+new Date(q.confirmed_at_utc||q.observed_at_utc).toLocaleString("en-US",{timeZone:"America/Chicago",month:"short",day:"numeric",hour:"numeric",minute:"2-digit"})+" CT)");}
   // Prioritize forecast-involved absences, then position relevance, not assumed starter importance.
   const impacted=p.injury_adjustments?.[p[side]]?.players||[];
   const weights={QB:0,OT:1,G:2,C:3,CB:4,DE:5,DT:6,LB:7,WR:8,TE:9,RB:10,S:11};
   const relevant=players.filter(x=>typeof x.player==="string"&&Object.hasOwn(weights,x.position)&&/^(out|doubtful|questionable|injured reserve)$/i.test(x.status||"")).sort((a,b)=>{
     const impact=x=>impacted.some(y=>y.player===x.player)?0:1;
     return impact(a)-impact(b)||weights[a.position]-weights[b.position]||(/questionable/i.test(a.status)?1:0)-(/questionable/i.test(b.status)?1:0);
   }).slice(0,2);
   if(relevant.length)injured.push(label+": "+relevant.map(x=>x.player+" ("+x.position+", "+x.status+")").join(", "));
 }
 if(!qb.length&&!injured.length)return null;
 const reportTime=options.injuries?.generated_at_utc;
 return {label:"Pregame personnel",text:[qb.length?"QB listings: "+qb.join("; ")+".":null,injured.length?"Reported injuries: "+injured.join("; ")+".":null].filter(Boolean).join(" "),source:(injured.length&&valid(reportTime)?"ESPN injury report "+new Date(reportTime).toLocaleString("en-US",{timeZone:"America/Chicago",month:"short",day:"numeric",hour:"numeric",minute:"2-digit"})+" CT. ":"")+"Starter listings and injury updates are separate from the forecast; confirm inactives."};
}
function nflFacts(p,options={}){
 if(!p)return [];
 const a=p?.analysis?.away,h=p?.analysis?.home,home=name(p?.home),away=name(p?.away),facts=[];
 const identity=(x,team)=>!x?.team||canon(x.team)===canon(team);
 if(!identity(a,p.away)||!identity(h,p.home))return [];
 const metrics=Array.isArray(p.analysis?.matchup_metrics)?p.analysis.matchup_metrics:[];
 const rank=x=>Number.isInteger(x)&&x>=1&&x<=32;
 const sides=[[away,home,"away_offense","home_defense"],[home,away,"home_offense","away_defense"]];
 const matchup=(label,subject,unit)=>{
   const metric=metrics.find(x=>x.label===label);
   const pairs=sides.flatMap(([team,opp,off,def])=>{
     const o=metric?.[off],d=metric?.[def];if(!finite(o?.value)||!finite(d?.value)||!rank(o.rank)||!rank(d.rank))return [];
     return [{team,opp,o,d,gap:d.rank-o.rank}];
   });
   if(!pairs.length)return null;
   pairs.sort((x,y)=>y.gap-x.gap);
   const lead=pairs[0],other=pairs[1],heading=lead.gap>=12?possessive(lead.team)+" "+subject+" opportunity":lead.o.rank<=8&&lead.d.rank<=8?possessive(lead.team)+" "+subject+" test":"The "+subject+" matchup";
   const view=x=>x.team+" average "+fmt(x.o.value,2)+" "+unit+" (#"+x.o.rank+"); "+x.opp+" allow "+fmt(x.d.value,2)+" (#"+x.d.rank+")";
   let text=view(lead)+".";
   if(other)text+=" "+(other.o.rank<=8&&other.d.rank<=8?"The reverse matchup pits a top-eight offense against a top-eight defense: ":"Going the other way, ")+view(other)+".";
   return {label:heading,text,source:"EPA = expected points added; higher on offense, lower allowed on defense."};
 };
 const rushing=matchup("EPA / rush","running game","EPA/rush"),passing=matchup("EPA / pass","passing game","EPA/pass");
 if(rushing)facts.push(rushing);if(passing)facts.push(passing);
 const red=metrics.find(x=>x.label==="Red-zone TD rate"),third=metrics.find(x=>x.label==="3rd down conversion");
 const percentage=(r,key)=>finite(r?.[key]?.value)&&r[key].value>=0&&r[key].value<=100;
 const relevant=sides.filter(([team,opp,off,def])=>percentage(red,off)&&percentage(red,def)).sort((x,y)=>(red[y[2]].rank<=8&&red[y[3]].rank<=8)-(red[x[2]].rank<=8&&red[x[3]].rank<=8));
 if(relevant.length){
   const [team,opp,off,def]=relevant[0];
   let txt=team+" score touchdowns on "+fmt(red[off].value)+"% of red-zone trips; "+opp+" allow them on "+fmt(red[def].value)+"%.";
   if(percentage(third,off)&&percentage(third,def))txt+=" "+team+" convert "+fmt(third[off].value)+"% of third downs; "+opp+" allow "+fmt(third[def].value)+"%.";
   facts.push({label:possessive(team)+" test on money downs",text:txt,source:"Prior completed games; a matchup to watch, not a causal forecast claim"});
 }
 const recap=(x,n)=>{const r=x?.recent_form;if(!Number.isInteger(r?.games)||r.games<1||!Number.isInteger(r.wins)||r.wins<0||r.wins>r.games)return null;return n+" won "+r.wins+" of the last "+r.games+(positive(r.avg_points_for)&&positive(r.avg_points_against)?" (averaged "+fmt(r.avg_points_for)+" scored and "+fmt(r.avg_points_against)+" allowed)":"");};
 const rec=[recap(a,away),recap(h,home)].filter(Boolean);
 const points=metrics.find(x=>x.label==="Points / game");
 const scoring=sides.flatMap(([team,opp,off,def])=>positive(points?.[off]?.value)&&positive(points?.[def]?.value)?[team+" average "+fmt(points[off].value)+" points a game; "+opp+" allow "+fmt(points[def].value)]:[]);
 const ranks=sides.flatMap(([team,opp,off,def])=>{const o=team===away?a:h,d=team===away?h:a;return rank(o?.offense_rank)&&rank(d?.defense_rank)?[team+" rank #"+o.offense_rank+" on offense; "+opp+" rank #"+d.defense_rank+" on defense"]:[];});
 if(rec.length||scoring.length)facts.push({label:"Recent scoring form",text:[rec.length?rec.join("; ")+".":null,scoring.length?scoring.join(". ")+".":null].filter(Boolean).join(" "),source:"Completed games only"});
 if(!rushing&&!passing&&ranks.length)facts.push({label:"Team efficiency",text:ranks.join(". ")+".",source:"FourthDown model efficiency ranks"});
 const outlook=scoringOutlook(p.projected_total,options.ml?.game_total?.candidate,options.line);if(outlook)facts.push(outlook);
 const personnel=availability(p,options);if(personnel)facts.push(personnel);
 return facts;
}
function collegeFacts(g,sport){
 const a=g?.advanced?.away,h=g?.advanced?.home,away=String(g?.away||"Away"),home=String(g?.home||"Home"),facts=[];
 if(sport==="ncaaf"){
   const ok=x=>x?.available===true;
   const success=(team,opp,off,def)=>ok(off)&&ok(def)&&finite(off.off_success)&&off.off_success>=0&&off.off_success<=1&&finite(def.def_success)&&def.def_success>=0&&def.def_success<=1?
      team+" succeeds on "+fmt(off.off_success*100)+"% of offensive plays; "+opp+" allows successful plays on "+fmt(def.def_success*100)+"%":null;
   const su=[success(away,home,a,h),success(home,away,h,a)].filter(Boolean);
   if(su.length)facts.push({label:"Staying on schedule",text:su.join(". ")+".",source:"Successful play rates from prior games"});
   const value=(team,opp,off,def)=>ok(off)&&ok(def)&&finite(off.off_epa)&&finite(def.def_epa)?team+" averages "+fmt(off.off_epa,2)+" expected points added per play; "+opp+" allows "+fmt(def.def_epa,2):null;
   const eff=[value(away,home,a,h),value(home,away,h,a)].filter(Boolean);
   if(eff.length)facts.push({label:"Can the defenses stop efficient drives?",text:eff.join(". ")+".",source:"Overall EPA/play; defensive pass and run splits unavailable"});
   const styles=[[away,a],[home,h]].filter(([t,x])=>ok(x)&&finite(x.pass_epa)&&finite(x.rush_epa));
   if(styles.length)facts.push({label:"Ground or air?",text:styles.map(([t,x])=>t+" averages "+fmt(x.rush_epa,2)+" EPA per rush and "+fmt(x.pass_epa,2)+" per pass").join("; ")+".",source:"Offensive play efficiency; not an opponent-specific run/pass defense split"});
 }else if(sport==="ncaam"){
   const ok=x=>Number.isInteger(x?.games)&&x.games>0;
   const efficiency=(team,opp,off,def)=>ok(off)&&ok(def)&&positive(off.off_efficiency)&&positive(def.def_efficiency)?team+" scores "+fmt(off.off_efficiency)+" points per 100 possessions; "+opp+" allows "+fmt(def.def_efficiency):null;
   const v=[efficiency(away,home,a,h),efficiency(home,away,h,a)].filter(Boolean);
   if(v.length)facts.push({label:"Who has the scoring advantage?",text:v.join(". ")+".",source:"Prior completed games"});
   const pace=(team,x)=>ok(x)&&positive(x.pace)?team+" averages "+fmt(x.pace)+" possessions per game":null;
   const pcs=[pace(away,a),pace(home,h)].filter(Boolean);
   if(pcs.length)facts.push({label:pcs.length===2&&Math.abs(a.pace-h.pace)>=4?"A clash of tempos":"Tempo to watch",text:pcs.join("; ")+".",source:"Recent sample, not projected possessions"});
   const percent=x=>positive(x)&&x<=100;
   const shot=(team,x)=>ok(x)&&percent(x.efg_pct)?team+" has "+fmt(x.efg_pct)+"% effective field-goal percentage":null;
   const shots=[shot(away,a),shot(home,h)].filter(Boolean);
   if(shots.length)facts.push({label:"Shot-making",text:shots.join("; ")+".",source:"Effective FG% incorporates the extra point from threes"});
   const possession=(team,x)=>ok(x)&&percent(x.turnover_pct)&&percent(x.off_rebound_pct)?team+" turns it over on "+fmt(x.turnover_pct)+"% of possessions and collects "+fmt(x.off_rebound_pct)+"% of available offensive rebounds":null;
   const pos=[possession(away,a),possession(home,h)].filter(Boolean);
   if(pos.length)facts.push({label:"Winning extra possessions",text:pos.join("; ")+".",source:"Own-team turnover and offensive rebounding rates"});
   if([a,h].some(x=>ok(x)&&x.games<5)&&facts.length)facts.push({label:"Small-sample caution",text:"One team has fewer than five games in this statistical sample. Read these comparisons with extra caution."});
 }
 const line=g?.display_lines?.display_only?g.display_lines:g?.lines;
 const outlook=scoringOutlook(g?.regular?.total,g?.ml?.total,line);
 if(outlook&&/^DraftKings/.test(line?.source||""))facts.push(outlook);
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
   return '<section class="fd-prediction-model is-'+key+'"><strong class="fd-prediction-model-title">'+title+'</strong>'+["away","home"].map(side=>'<div class="fd-prediction-team">'+logo(side)+'<span>'+esc(name(g[side]))+'<small>'+esc(g[side])+'</small></span><b>'+esc(valid?e[side]:"—")+'</b>'+(chance?'<small class="fd-prediction-chance">'+chance[side]+(chance.adjusted?' win est.':options.nfl?' ahead in draws':' win')+'</small>':'')+'</div>').join("")+
   (finite(options.totals?.[key])?'<small class="fd-prediction-tie">Model total: '+fmt(options.totals[key])+' points</small>':'')+(chance?.tie?'<small class="fd-prediction-tie">'+(chance.adjusted?'Final tie est.: ':options.nfl?'Equal score draws: ':'Tie: ')+chance.tie+'</small>':'')+
   (!valid?'<small class="fd-prediction-tie">No matching whole-number score available.</small>':'')+'</section>';
 }).join("");
 return '<div class="fd-prediction-band" aria-label="'+esc(label)+'"><h3>'+esc(label)+'</h3><div class="fd-prediction-grid">'+panels+'</div><p>Whole-number score examples and win chances, where available. Estimates account for overtime when supported; not guaranteed outcomes.</p></div>';
}
return {winnerChance,nflFacts,collegeFacts,analysisHtml,scoreBand,selectLine,availability,scoringOutlook};
});