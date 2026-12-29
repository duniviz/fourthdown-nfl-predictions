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
 const sides=[[away,home,"away_offense","home_defense",a,h],[home,away,"home_offense","away_defense",h,a]];
 const metric=label=>metrics.find(x=>x.label===label);
 const pair=(label,off,def)=>{const m=metric(label),o=m?.[off],d=m?.[def];return finite(o?.value)&&finite(d?.value)&&rank(o.rank)&&rank(d.rank)?{o,d}:null;};
 const recent=x=>{const r=x?.recent_form;
   return Number.isInteger(r?.games)&&r.games>=1&&r.games<=5&&Number.isInteger(r.wins)&&r.wins>=0&&r.wins<=r.games&&positive(r.avg_points_for)&&positive(r.avg_points_against)?r:null;
 };
 const recentA=recent(a),recentH=recent(h);
 const recentPairs=sides.flatMap(([team,opp,off,def,x,y])=>{
   const r=recent(x),d=recent(y);return r&&d?[{team,opp,r,d,strength:r.avg_points_for+d.avg_points_against}]:[];
 }).sort((x,y)=>y.strength-x.strength);
 if(recentPairs.length){
   const lead=recentPairs[0],other=recentPairs[1];
   const text="The "+lead.team+" won "+lead.r.wins+" of the last "+lead.r.games+", scoring "+fmt(lead.r.avg_points_for)+" points a game. The "+lead.opp+" allowed "+fmt(lead.d.avg_points_against)+" points per game over their last "+lead.d.games+". "+
     (other?"The "+other.team+" won "+other.r.wins+" of the last "+other.r.games+", averaging "+fmt(other.r.avg_points_for)+" points per game; the "+other.opp+" have recently allowed "+fmt(other.d.avg_points_against)+".":"");
   facts.push({label:"Recent scoring form",text});
 }else{
   const points=metric("Points / game");
   const parts=sides.flatMap(([team,opp,off,def])=>positive(points?.[off]?.value)&&positive(points?.[def]?.value)?[team+" average "+fmt(points[off].value)+" points a game; "+opp+" allow "+fmt(points[def].value)+"."]:[]);
   if(parts.length)facts.push({label:"Scoring backdrop",text:parts.join(" ")});
 }
 // Add a concrete yardage-versus-defense read to the season/scoring context,
 // but do not pretend the two averages are an estimated matchup outcome.
 const yards=sides.flatMap(([team,opp,off,def])=>{
   const q=pair("Yards / play",off,def);
   return q&&positive(q.o.value)&&positive(q.d.value)&&q.o.value<=15&&q.d.value<=15?[{team,opp,...q}]:[];
 }).sort((x,y)=>Math.abs(y.o.value-y.d.value)-Math.abs(x.o.value-x.d.value));
 if(yards.length&&Math.abs(yards[0].o.value-yards[0].d.value)>=.5){
   const x=yards[0];
   facts.push({label:"Moving the chains",text: x.team+" average "+fmt(x.o.value)+" yards per offensive play, while "+x.opp+" allow "+fmt(x.d.value)+". "+(x.o.rank<=8&&x.d.rank>=17?"That is a productive offense against a defense that has allowed more yardage.":x.d.rank<=8&&x.o.rank>=17?"That defense could make sustained drives harder.":"Watch whether the offense can maintain its usual efficiency."),source:"Season averages, not a forecast of tonight's yards per play."});
 }
 // Select genuine mismatches rather than printing every ranking. Sacks and
 // turnovers use their opposite rank directions correctly: #1 defense creates
 // the most, while #1 offense gives up the fewest.
 const angles=[];
 for(const [team,opp,off,def] of sides){
   const sacks=pair("Sacks / game",off,def);
   if(sacks&&positive(sacks.o.value)&&positive(sacks.d.value)&&sacks.o.rank-sacks.d.rank>=12&&sacks.d.rank<=10){
     angles.push({priority:sacks.o.rank-sacks.d.rank+3,kind:"protection",label:possessive(opp)+" pass rush could cause problems",
       text:"The "+opp+" average "+fmt(sacks.d.value)+" sacks a game (#"+sacks.d.rank+" in the NFL). The "+team+" give up "+fmt(sacks.o.value)+" (#"+sacks.o.rank+" for fewest sacks allowed). Keeping the quarterback upright will be important for the "+team+"."});
   }
   const turn=pair("Turnovers / game",off,def);
   if(turn&&positive(turn.o.value)&&positive(turn.d.value)&&turn.o.rank-turn.d.rank>=12&&turn.d.rank<=10){
     angles.push({priority:turn.o.rank-turn.d.rank,kind:"turnovers",label:opp+" could capitalize on mistakes",
       text:team+" give the ball away "+fmt(turn.o.value)+" times per game, while "+opp+" force "+fmt(turn.d.value)+". Protecting the ball could be crucial to "+possessive(team)+" chances."});
   }
   for(const [stat,subject,verb] of [["EPA / pass","passing game","passing"],["EPA / rush","running game","running"]]){
     const q=pair(stat,off,def);if(!q)continue;
     const gap=q.d.rank-q.o.rank;
     if(Math.abs(gap)<12&&!(q.o.rank<=8&&q.d.rank<=8))continue;
     const advantage=gap>=12,defense=gap<=-12;
     const label=advantage?possessive(team)+" "+subject+" opportunity":defense?possessive(opp)+" defense may limit the "+subject:possessive(team)+" "+subject+" faces a strong defense";
     const text=team+" rank #"+q.o.rank+" in "+verb+" efficiency (scoring value per play), while "+opp+" rank #"+q.d.rank+" at defending it. "+
          (advantage?"That gives "+team+" a potential way to move the ball consistently.":defense?team+" may have trouble creating scoring chances this way.":"A strength-on-strength matchup to watch.");
     angles.push({priority:Math.abs(gap)+(advantage&&q.o.rank<=8?2:0),kind:verb,label,text});
   }
   const red=pair("Red-zone TD rate",off,def);
   if(red&&[red.o.value,red.d.value].every(x=>positive(x)&&x<=100)&&(Math.abs(red.d.rank-red.o.rank)>=12||red.o.rank<=8&&red.d.rank<=8)){
     angles.push({priority:Math.abs(red.d.rank-red.o.rank),kind:"finishing",label:"Finishing drives: "+team+" vs. "+opp,
       text:team+" score touchdowns on "+fmt(red.o.value)+"% of trips inside the 20; "+opp+" allow touchdowns on "+fmt(red.d.value)+"% of such trips. Whether "+team+" finish those drives with touchdowns instead of field goals could affect the score."});
   }
 }
 // Prefer a distinct topic on each card; keep full preview concise.
 const picked=new Set(),keyAngles=[];
 for(const angle of angles.sort((x,y)=>y.priority-x.priority)){
   if(picked.has(angle.kind))continue;
   picked.add(angle.kind);keyAngles.push({label:angle.label,text:angle.text});
   if(keyAngles.length===3)break;
 }
 if(!keyAngles.length){
   const red=metric("Red-zone TD rate");
   const candidates=sides.flatMap(([team,opp,off,def])=>{
      const o=red?.[off]?.value,d=red?.[def]?.value;
      return [o,d].every(x=>positive(x)&&x<=100)?[{team,opp,o,d}]:[];
   });
   if(candidates.length){const x=candidates.sort((a,b)=>b.o+b.d-a.o-a.d)[0];keyAngles.push({label:"Finishing drives",text:x.team+" turn "+fmt(x.o)+"% of trips inside the 20 into touchdowns; "+x.opp+" allow touchdowns on "+fmt(x.d)+"% of those trips."});}
 }
 facts.push(...(options.compact?keyAngles.slice(0,1):keyAngles));
 const line=options.line,total=finite(line?.total)&&line.total>0?line.total:null;
 const currentWeek=Number(p.week);
 const countAbove=(r)=>{
   if(!r||!Array.isArray(r.results)||r.results.length!==r.games||!Number.isInteger(currentWeek)||
      new Set(r.results.map(x=>x.week)).size!==r.games||r.results.some(x=>!Number.isInteger(x.week)||x.week<1||x.week>=currentWeek||!positive(x.points_for)||!positive(x.points_against)))return null;
   return r.results.filter(x=>x.points_for+x.points_against>total).length;
 };
 if(total!==null){
   const ca=countAbove(recentA),ch=countAbove(recentH);
   const outlook=scoringOutlook(p.projected_total,options.ml?.game_total?.candidate,line);
   if(ca!==null&&ch!==null){
      const aTotal=p.projected_total,mTotal=options.ml?.game_total?.candidate;
      const summary=[finite(aTotal)?"Our Model projects "+fmt(aTotal):null,finite(mTotal)?"ML projects "+fmt(mTotal):null].filter(Boolean).join("; ");
      const relation=finite(aTotal)&&finite(mTotal)&&Math.abs(mTotal-total)<1&&Math.abs(aTotal-total)>=1?" The ML forecast is essentially at the line.":finite(aTotal)&&finite(mTotal)&&Math.abs(aTotal-total)<1&&Math.abs(mTotal-total)>=1?" Our Model is essentially at the line.":"";
      const text=ca+" of the "+possessive(away)+" last "+recentA.games+" games and "+ch+" of the "+possessive(home)+" last "+recentH.games+" finished above the saved "+fmt(total)+"-point line."+(summary?" "+summary+" combined points."+relation:"");
      facts.push({label:"Scoring outlook",text:text.trim(),source:"Past final scores compared with this game's saved line, not past betting results."});
   }else if(outlook&&!options.compact)facts.push(outlook);
 }
 if(!options.compact){const personnel=availability(p,options);if(personnel)facts.push(personnel);}
 return facts;
}
// Actual recent results, captured with the forecast rather than fetched after kickoff.
function collegeRecent(g,sport){
 const c=g?.matchup_context,at=Date.parse(c?.as_of),kick=Date.parse(g?.kickoff);
 const source=sport==="ncaaf"?"Completed FBS vs FBS schedule games":"Completed ESPN college basketball schedule games";
 if(!c||c.source!==source||String(c.game_id)!==String(g.id)||Date.parse(c.kickoff)!==kick||!(at<kick))return null;
 const sides=["away","home"].map(side=>{
   const team=c[side],rows=team?.last_games;
   if(team?.team!==g[side]||!Array.isArray(rows)||rows.length<1||rows.length>5||
      !Number.isInteger(team.season_games)||team.season_games<rows.length||
      new Set(rows.map(r=>r.id)).size!==rows.length||rows.some(r=>!r.id||String(r.id)===String(g.id)||!(Date.parse(r.kickoff)+8*3600000<=at)||
      !Number.isInteger(r.scored)||r.scored<0||!Number.isInteger(r.allowed)||r.allowed<0))return null;
   return {team:g[side],rows,n:rows.length,wins:rows.filter(r=>r.scored>r.allowed).length,
     scored:rows.reduce((sum,r)=>sum+r.scored,0)/rows.length,allowed:rows.reduce((sum,r)=>sum+r.allowed,0)/rows.length};
 });
 return sides.every(Boolean)?sides:null;
}
function recentMatchupFacts(g,sport){
 const r=collegeRecent(g,sport);
 if(!r)return [];
 const [a,h]=r,note=sport==="ncaaf"?"Against FBS opponents in the current season.":"Current-season completed games.";
 const recap=x=>x.team+" went "+x.wins+"–"+(x.n-x.wins)+" in "+x.n+" games, averaging "+fmt(x.scored)+" scored and "+fmt(x.allowed)+" allowed.";
 const gap=h.allowed-a.allowed,meaningful=sport==="ncaaf"?5:6;
 let heading="Recent scoring and defense",text=recap(a)+" "+recap(h);
 if(a.n>=3&&h.n>=3&&Math.abs(gap)>=meaningful){
   const weaker=gap>0?h:a,other=gap>0?a:h;
   heading=possessive(weaker.team)+" recent defensive struggles";
   text=weaker.team+" went "+weaker.wins+"–"+(weaker.n-weaker.wins)+" in its last "+weaker.n+" games, allowing "+fmt(weaker.allowed)+" points per game. "+other.team+" averaged "+fmt(other.scored)+" points over its last "+other.n+" and allowed "+fmt(other.allowed)+". "+other.team+" could benefit if "+weaker.team+" continues to give up points at that rate.";
 }
 const facts=[{label:heading,text,source:note}];
 const line=g?.lines,total=line?.total;
 if(finite(total)&&total>0&&/^DraftKings/.test(line?.source||"")){
   const count=x=>x.rows.filter(r=>r.scored+r.allowed>total).length;
   const low=x=>x.rows.filter(r=>r.scored+r.allowed<total).length;
   const highA=count(a),highH=count(h),lowA=low(a),lowH=low(h);
   const totals=[g.regular?.total,g.ml?.total],valid=totals.every(positive);
   const heading="Scoring outlook";
   let text;
   if(a.n>=3&&h.n>=3&&highA/a.n>=.6&&highH/h.n>=.6)
      text=highA+" of "+possessive(a.team)+" last "+a.n+" games and "+highH+" of "+possessive(h.team)+" last "+h.n+" finished above the saved "+fmt(total)+"-point line.";
   else if(a.n>=3&&h.n>=3&&lowA/a.n>=.6&&lowH/h.n>=.6)
      text=lowA+" of "+possessive(a.team)+" last "+a.n+" games and "+lowH+" of "+possessive(h.team)+" last "+h.n+" finished below the saved "+fmt(total)+"-point line.";
   else text="Compared with the saved "+fmt(total)+"-point line, "+highA+" of "+possessive(a.team)+" last "+a.n+" games and "+highH+" of "+possessive(h.team)+" last "+h.n+" finished higher.";
   if(valid)text+=" Our Model projects "+fmt(totals[0])+" combined points; ML projects "+fmt(totals[1])+".";
   facts.push({label:heading,text,source:"Past final scores compared with this game's saved line, not past betting results."});
 }
 return facts;
}
function collegeFacts(g,sport){
 const a=g?.advanced?.away,h=g?.advanced?.home,away=String(g?.away||"Away"),home=String(g?.home||"Home"),facts=recentMatchupFacts(g,sport),hasRecent=facts.length>0;
 if(sport==="ncaaf"){
   const ok=x=>x?.available===true;
   const rate=x=>finite(x)&&x>=0&&x<=1;
   const pct=x=>fmt(x*100,0)+"%";
   const both=ok(a)&&ok(h);
   const compare=(key,lower=false,threshold=.025)=>{
      if(!both||!finite(a[key])||!finite(h[key]))return null;
      const diff=(a[key]-h[key])*(lower?-1:1);
      return Math.abs(diff)<threshold?null:diff>0?away:home;
   };
   const rates=both&&[a.off_success,h.off_success,a.def_success,h.def_success].every(rate);
   if(rates&&!hasRecent){
     const offense=compare("off_success"),defense=compare("def_success",true);
     const headline=offense&&defense&&offense!==defense?offense+" moves the ball more consistently; "+defense+" stops opponents more often":offense&&defense===offense?offense+" has been more consistent on both sides":offense?offense+" has moved the ball more consistently":defense?defense+" has been better at limiting offensive gains":"Neither team has a clear consistency edge";
     const text=possessive(away)+" offense makes useful gains on "+pct(a.off_success)+" of plays, compared with "+pct(h.off_success)+" for "+home+". "+possessive(home)+" defense allows useful gains on "+pct(h.def_success)+" of plays versus "+pct(a.def_success)+" for "+away+".";
     facts.push({label:headline,text,source:"A useful gain is a play that keeps the offense on track for a first down."});
   }
   if(both&&[a.off_epa,h.off_epa,a.def_epa,h.def_epa].every(finite)){
     const offense=compare("off_epa",false,.04),defense=compare("def_epa",true,.04);
     // Avoid restating the same conclusion when the two efficiency measures agree.
     const same=rates&&offense===compare("off_success")&&defense===compare("def_success",true);
     if(!hasRecent&&!same&&(offense||defense)){
       const offenseText=offense?possessive(offense)+" offense has done more to improve its scoring chances on each play.":"The offenses have gained similar scoring value per play.";
       const defenseText=defense?possessive(defense)+" defense has done a better job limiting opponents' scoring chances.":"The defenses have allowed similar scoring value per play.";
       facts.push({label:"Creating scoring chances",text:offenseText+" "+defenseText});
     }
   }
   const styles=[[away,a],[home,h]].filter(([t,x])=>ok(x)&&finite(x.pass_epa)&&finite(x.rush_epa));
   const distinct=styles.filter(([t,x])=>Math.abs(x.rush_epa-x.pass_epa)>=.05);
   if(distinct.length)facts.push({label:"What to watch on offense",text:distinct.map(([t,x])=>{
      const opp=t===away?home:away,def=t===away?h:a,run=x.rush_epa>x.pass_epa;
      const base=possessive(t)+" strongest offensive approach has been "+(run?"running":"passing")+".";
      return base+(rates?" The "+opp+" defense allowed useful gains on "+pct(def.def_success)+" of plays. Watch whether "+t+" can sustain drives using its strength.":"");
   }).join(" "),source:"Overall defense only; separate run/pass defense results aren't available."});

 }else if(sport==="ncaam"){
   const ok=x=>Number.isInteger(x?.games)&&x.games>0;
   const both=ok(a)&&ok(h);
   const percent=x=>positive(x)&&x<=100;
   const pair=key=>both&&positive(a[key])&&positive(h[key]);
   const lead=(key,lower=false)=>((a[key]-h[key])*(lower?-1:1)>0?away:home);
   if(pair("off_efficiency")&&pair("def_efficiency")&&!hasRecent){
     const off=Math.abs(a.off_efficiency-h.off_efficiency)>=3?lead("off_efficiency"):null;
     const def=Math.abs(a.def_efficiency-h.def_efficiency)>=3?lead("def_efficiency",true):null;
     const heading=off&&def&&off!==def?off+" scores more efficiently; "+def+" defends better":off&&def===off?off+" has been more efficient on both ends":off?off+" has scored more efficiently":def?def+" has defended better":"Similar scoring efficiency";
     facts.push({label:heading,text:"Over 100 possessions, "+away+" scores "+fmt(a.off_efficiency,0)+" points and gives up "+fmt(a.def_efficiency,0)+". "+home+" scores "+fmt(h.off_efficiency,0)+" and gives up "+fmt(h.def_efficiency,0)+". That compares scoring at the same pace."});
   }
   if(pair("pace")&&Math.abs(a.pace-h.pace)>=4)facts.push({label:lead("pace")+" plays at a faster pace",text:away+" averages "+fmt(a.pace,0)+" possessions per game versus "+fmt(h.pace,0)+" for "+home+". More possessions usually mean more scoring opportunities."});
   if(both&&percent(a.efg_pct)&&percent(h.efg_pct)&&Math.abs(a.efg_pct-h.efg_pct)>=2)facts.push({label:lead("efg_pct")+" has been shooting better",text:away+" has "+fmt(a.efg_pct)+"% shooting efficiency versus "+fmt(h.efg_pct)+"% for "+home+" when giving threes extra credit."});
   const advantages=[];
   if(both&&percent(a.turnover_pct)&&percent(h.turnover_pct)&&Math.abs(a.turnover_pct-h.turnover_pct)>=2)advantages.push(possessive(lead("turnover_pct",true))+" offense gives the ball away less often ("+away+" "+fmt(a.turnover_pct)+"%, "+home+" "+fmt(h.turnover_pct)+"% of possessions).");
   if(both&&percent(a.off_rebound_pct)&&percent(h.off_rebound_pct)&&Math.abs(a.off_rebound_pct-h.off_rebound_pct)>=3)advantages.push(possessive(lead("off_rebound_pct"))+" offense creates more second chances by grabbing a higher share of missed shots ("+away+" "+fmt(a.off_rebound_pct)+"%, "+home+" "+fmt(h.off_rebound_pct)+"%).");
   if(advantages.length)facts.push({label:"Extra scoring chances",text:advantages.join(" ")});
   if([a,h].some(x=>ok(x)&&x.games<5)&&facts.length)facts.push({label:"Limited history",text:"One team has fewer than five games in this sample."});
 }
 const line=g?.display_lines?.display_only?g.display_lines:g?.lines;
 const outlook=scoringOutlook(g?.regular?.total,g?.ml?.total,line);
 if(outlook&&/^DraftKings/.test(line?.source||"")&&!facts.some(f=>f.label==="Scoring outlook"))facts.push(outlook);
 return facts;
}
function analysisHtml(facts,options={}){
 const rows=(facts||[]).map(f=>'<article class="fd-preview-analysis-item"><strong>'+esc(f.label)+'</strong><p>'+esc(f.text)+'</p>'+(f.source?'<small>'+esc(f.source)+'</small>':'')+'</article>').join("");
 return '<details class="fd-preview-analysis"'+(options.open?' open':'')+'><summary>Matchup Analysis</summary><div class="fd-preview-analysis-body">'+(rows||'<p>Comparable pregame team statistics are unavailable for this matchup.</p>')+'<p class="fd-preview-analysis-note">Matchup context from earlier games, not a promise or an explanation of every model weight.</p></div></details>';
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