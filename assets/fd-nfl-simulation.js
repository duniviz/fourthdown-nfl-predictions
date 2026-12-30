/* NFL matchup-only panel. Does not write official forecasts, odds or grades. */
(function(root){
 "use strict";
 const DRAWS=10000;
 const value=x=>x===null||x===undefined||x===""||typeof x==="boolean"||!Number.isFinite(Number(x))?null:Number(x);
 const eq=(a,b)=>value(a)!==null&&value(b)!==null&&Math.abs(Number(a)-Number(b))<.0001;
 const stamp=x=>Date.parse(x||"");
 const positive=x=>value(x)!==null&&Number(x)>=0;
 const marketKeys={winner:["home","away","push"],spread:["home","away","push"],total:["over","under","push"]};
 function exactCounts(raw,key){
   const keys=marketKeys[key];
   if(!keys||!raw||keys.some(k=>!Number.isInteger(raw[k])||raw[k]<0)||keys.reduce((sum,k)=>sum+raw[k],0)!==DRAWS)return null;
   return Object.fromEntries(keys.map(k=>[k,raw[k]]));
 }
 // Winner-only probability estimate; leave all 10K score/market counts intact.
 // 2017–23 final tie frequency / raw tied-score frequency, rounded to 0.14.
 const WINNER_METHOD="nfl-ot-winner-v1", TIE_RETAINED=0.14;
 function regularSeason(id){return /^\d{4}_(0[1-9]|1[0-8])_/.test(String(id||""));}
 function winnerEstimate(raw,id){
   const w=exactCounts(raw,"winner");
   if(!regularSeason(id)||!w||w.home+w.away===0)return null;
   const tie=w.push*TIE_RETAINED/DRAWS, remaining=1-tie;
   return {method:WINNER_METHOD,home:remaining*w.home/(w.home+w.away),
           away:remaining*w.away/(w.home+w.away),tie};
 }
 function regularWinnerEstimate({projection,game,row,simulationAt,forecastAt,canonical=x=>x,now=Date.now()}){
   if(!projection||!game||!row||row.game_id!==projection.game_id||row.simulations!==DRAWS)return null;
   const k=stamp(projection.kickoff_utc),g=stamp(game.date),s=stamp(simulationAt),f=stamp(forecastAt);
   if(![k,g,s,f].every(Number.isFinite)||k!==g||stamp(row.kickoff_utc)!==k||f>s||s>=k||s>now||now>=k||["in","post"].includes(game.state))return null;
   if(canonical(row.home)!==canonical(game.home.abbr)||canonical(row.away)!==canonical(game.away.abbr))return null;
   if(!Array.isArray(row.forecast_points)||!eq(row.forecast_points[0],projection.projected_home_score)||!eq(row.forecast_points[1],projection.projected_away_score))return null;
   return winnerEstimate(row.raw_counts?.winner,projection.game_id);
 }
 function exactSummary(raw){
   if(!raw||typeof raw!=="object"||!raw.median||!raw.mode)return null;
   const dimensions=["home","away","margin","total"];
   const valid=(x,key,median)=>typeof x==="number"&&Number.isFinite(x)&&(key==="margin"||x>=0)&&Number.isSafeInteger(median?x*2:x);
   const median={},mode={};
   for(const key of dimensions){
     const med=raw.median[key],most=raw.mode[key];
     if(!valid(med,key,true)||!(most===null||valid(most,key,false)))return null;
     median[key]=med;mode[key]=most;
   }
   const pair=raw.score_pair_mode;
   if(!(pair===null||(Array.isArray(pair)&&pair.length===2&&valid(pair[0],"home",false)&&valid(pair[1],"away",false))))return null;
   return {median,mode,score_pair_mode:pair===null?null:[...pair]};
 }
 function sameGame(lock,game,canonical){
   return !!lock?.game_id&&stamp(lock.kickoff_utc)===stamp(game?.date)&&canonical(lock.home)===canonical(game?.home?.abbr)&&canonical(lock.away)===canonical(game?.away?.abbr);
 }
 // Render only immutable, quote-matched counts. A started game is never resimulated.
 function fromLock(lock,game,canonical,now){
   if(!sameGame(lock,game,canonical)||lock.lock_status!=="official")return null;
   const k=stamp(lock.kickoff_utc), f=stamp(lock.forecast_at_utc), cap=stamp(lock.captured_at_utc);
   const ev=lock.pregame_simulation, s=stamp(ev?.regular_simulated_at), saved=stamp(ev?.saved_at);
   if(ev?.draws!==DRAWS||ev.method!=="nfl-matchup-panel-v1"||stamp(ev.forecast_at)!==f||!(f<=s&&s<=saved&&f<=cap&&cap<=saved&&saved<k&&saved<=now))return null;
   const models={},line={};
   const validQuote=(key,field)=>{
     const q=ev.quotes?.[key], quoted=stamp(q?.quoted), observed=stamp(q?.observed);
     const qtime=stamp(lock[field+"_updated_at_utc"]||lock.dk_at_utc), otime=stamp(lock[field+"_observed_at_utc"]||lock.dk_at_utc);
     return eq(q?.value,lock[field])&&quoted===qtime&&observed===otime&&quoted<=observed&&observed<=cap;
   };
   for(const name of ["regular","ml"]){
     if(name==="ml"){
       // Verify the saved model evidence belongs to this exact locked forecast.
       const valid=["game_margin_home","game_total"].every(key=>{
         const i=ev.ml_inputs?.[key], e=lock.game_ml_card_evidence?.[key];
         return i&&e&&i.model===e.selected?.model&&typeof i.source_commit==="string"&&i.source_commit.length>0&&i.source_commit===e.source_commit&&e.game_id===lock.game_id&&e.player_id==="GAME"&&e.market===key&&
           stamp(e.kickoff_utc)===k&&stamp(e.source_forecast_at_utc)===f&&f<=stamp(e.generated_at_utc)&&stamp(e.generated_at_utc)<=stamp(e.published_at_utc)&&stamp(e.published_at_utc)<=cap&&
           eq(i.candidate,e.predictions?.[i.model])&&(i.model!=="combined_total_v1"||eq(i.base_total,e.combined_total_source?.raw_value));
       });
       if(!valid)continue;
     }
     const v=ev.models?.[name], winner=exactCounts(v?.winner,"winner");
     if(!winner)continue;
     const m={winner};
     if(ev.winner_estimate_method===WINNER_METHOD){const estimate=winnerEstimate(winner,lock.game_id);if(estimate)m.winner_estimate=estimate;}
     const summary=exactSummary(ev.score_draw_summaries?.[name]);
     if(summary)m.score_draw_summary=summary;
     for(const [market,field,target] of [["spread","dk_home_spread","home_spread"],["total","dk_total","total"]]){
       const c=exactCounts(v?.[market],market);
       if(c&&validQuote(market,field)){m[market]=c;line[target]=Number(lock[field]);}
     }
     models[name]=m;
   }
   if(!models.regular)return null;
   const name=x=>x.name||x.abbr;
   return {home:name(game.home),away:name(game.away),simulation:{draws:DRAWS,line,models},hasMl:!!models.ml,
     missingLine:line.home_spread===undefined||line.total===undefined,locked:true};
 }
 const counts=(positive,negative,push,names)=>{
   const vals=[positive,negative,push].map(value);
   if(vals.some(x=>x===null||x<0||x>100)||Math.abs(vals.reduce((a,b)=>a+b)-100)>.151)return null;
   return Object.fromEntries(names.map((k,i)=>[k,Math.round(vals[i]*DRAWS/100)]));
 };
 // These paths are the same forecast sources used by the matchup comparison.
 function selected(projection,rotate){
   const ml={...(projection?.game_ml_shadow?.markets||{})};
   for(const key of ["game_margin_home","game_total"]){
     const r=rotate?.(projection.game_id,"GAME",key);
     if(r)ml[key]=r;
   }
   return ml;
 }
 function seed(id){
   let h=2166136261;
   for(const c of String(id))h=Math.imul(h^c.charCodeAt(0),16777619);
   // Mulberry32. No network or browser entropy is required for a stable panel.
   return ()=>{h=(h+0x6d2b79f5)|0;let t=Math.imul(h^h>>>15,1|h);t=(t+Math.imul(t^t>>>7,61|t))^t;return ((t^t>>>14)>>>0)/4294967296;};
 }
 function mlSimulation(key,margin,total,market,baseTotal=total){
   const rng=seed(key), shiftRng=seed(key+"|common-total-shift");
   const normal=()=>Math.sqrt(-2*Math.log(1-rng()))*Math.cos(2*Math.PI*rng());
   const home=(baseTotal+margin)/2,away=(baseTotal-margin)/2,shift=(total-baseTotal)/2,ts=[],hs=[],as=[],ms=[],pairs=new Map();
   const r={winner:{home:0,away:0,push:0}};
   if(market.home_spread!==undefined)r.spread={home:0,away:0,push:0};
   if(market.total!==undefined)r.total={over:0,under:0,push:0};
   for(let i=0;i<DRAWS;i++){
     // Reuse the widths of the existing NFL simulation, not the college distribution.
     const pace=3*normal();
     let h=Math.max(0,Math.round(home+pace+10*normal()));
     let a=Math.max(0,Math.round(away+pace+10*normal()));
     // Independent equal integer shift preserves every original winner and spread draw.
     if(shift){const whole=Math.floor(shift), common=Math.max(-Math.min(h,a),whole+(shiftRng()<shift-whole?1:0));h+=common;a+=common;}
     const t=h+a, m=h-a;
     ts.push(t);hs.push(h);as.push(a);ms.push(m);const key=h+","+a;pairs.set(key,(pairs.get(key)||0)+1);
     r.winner[m>0?"home":m<0?"away":"push"]++;
     if(r.spread){const d=m+market.home_spread;r.spread[d>0?"home":d<0?"away":"push"]++;}
     if(r.total){const d=t-market.total;r.total[d>0?"over":d<0?"under":"push"]++;}
   }
   const mode=map=>{const max=Math.max(...map.values());const top=[...map].filter(x=>x[1]===max);return top.length===1?top[0][0]:null;};
   const med={},modes={};
   for(const [k,vals] of Object.entries({home:hs,away:as,margin:ms,total:ts})){
     vals.sort((a,b)=>a-b);med[k]=(vals[DRAWS/2-1]+vals[DRAWS/2])/2;
     const freq=new Map();for(const v of vals)freq.set(v,(freq.get(v)||0)+1);modes[k]=mode(freq);
   }
   const pair=mode(pairs);r.score_draw_summary={median:med,mode:modes,score_pair_mode:pair===null?null:pair.split(",").map(Number)};
   r.total_range=[ts[Math.floor(.1*(DRAWS-1))],ts[Math.floor(.9*(DRAWS-1))]];
   return r;
 }
 function build({projection,game,row,simulationAt,forecastAt,line,candidates,lock,canonical=x=>x,now=Date.now()}){
   if(now>=stamp(game?.date)||["in","post"].includes(game?.state))return fromLock(lock,game,canonical,now);
   if(!projection||!game||!row||row.game_id!==projection.game_id||row.simulations!==DRAWS)return null;
   const k=stamp(projection.kickoff_utc),g=stamp(game.date),s=stamp(simulationAt),f=stamp(forecastAt);
   if(![k,g,s,f].every(Number.isFinite)||k!==g||f>s||s>=k||s>now)return null;
   if(canonical(row.home)!==canonical(game.home.abbr)||canonical(row.away)!==canonical(game.away.abbr))return null;
   const market={}, regular={};
   regular.winner=exactCounts(row.raw_counts?.winner,"winner")||counts(row.home_win_pct,row.away_win_pct,row.tie_pct,["home","away","push"]);
   if(!regular.winner)return null;
   const estimate=regularWinnerEstimate({projection,game,row,simulationAt,forecastAt,canonical,now});
   if(estimate)regular.winner_estimate=estimate;
   if(positive(row.total_p10)&&positive(row.total_p90)&&Number(row.total_p10)<=Number(row.total_p90)){
     regular.total_range=[Number(row.total_p10),Number(row.total_p90)];
   }
   if(eq(row.dk_home_spread,line?.home_spread)){
     const spread=exactCounts(row.raw_counts?.spread,"spread")||counts(row.home_cover_pct,row.away_cover_pct,row.spread_push_pct,["home","away","push"]);
     if(spread){regular.spread=spread;market.home_spread=Number(line.home_spread);}
   }
   if(eq(row.dk_total,line?.total)){
     const total=exactCounts(row.raw_counts?.total,"total")||counts(row.over_cover_pct,row.under_cover_pct,row.total_push_pct,["over","under","push"]);
     if(total){regular.total=total;market.total=Number(line.total);}
   }
   const summary=exactSummary(row.score_draw_summary);
   if(summary)regular.score_draw_summary=summary;
   const models={regular};
   const m=value(candidates?.game_margin_home?.candidate),t=value(candidates?.game_total?.candidate);
   const pregame=now<k&&!["in","post"].includes(game.state);
   if(pregame&&m!==null&&t!==null&&t>0&&Math.abs(m)<=t){
     const base=value(candidates?.game_total?.base_total);
     models.ml=mlSimulation(projection.game_id+"|"+projection.kickoff_utc+"|ml-v1",m,t,market,base!==null&&base>0&&Math.abs(m)<=base&&Math.abs(t-base)<=4.011?base:t);
     const estimate=winnerEstimate(models.ml.winner,projection.game_id);if(estimate)models.ml.winner_estimate=estimate;
   }
   const name=x=>x.name||x.abbr;
   return {home:name(game.home),away:name(game.away),simulation:{draws:DRAWS,line:market,models},
           hasMl:!!models.ml,missingLine:market.home_spread===undefined||market.total===undefined};
 }
 function render(input,result=build(input)){
   if(!result||!root.collegeSim)return null;
   const notes=[result.locked?"Saved before kickoff. These chances do not change during the game.":"Regular uses the saved NFL simulation. ML uses the same scoring variability around its own forecast."];
   if(Object.values(result.simulation.models).some(m=>m.winner_estimate))notes.push("Winner estimates allow for overtime; spread and total still count the original score draws. Not validated betting confidence.");
   else notes.push("Equal score draws are not estimates of final NFL ties.");
   if(!result.hasMl)notes.push(result.locked?"No verified ML simulation was saved for this game.":"A complete ML score projection is not available for this panel.");
   if(result.simulation?.line?.home_spread===undefined)notes.push(result.locked?"Spread simulation was not saved before kickoff for this DraftKings line.":"No spread simulation currently matches the DraftKings line.");
   if(result.simulation?.line?.total===undefined)notes.push(result.locked?"Total simulation was not saved before kickoff for this DraftKings line.":"No total simulation currently matches the DraftKings line.");
   const historyMarkets={regular:[],ml:[]};
   // Rounded-percent fallbacks cannot establish exact 10K bucket membership.
   // For current spread/total require the same numerical and verified quote
   // timestamp as the simulation source, not just a stale matching number.
   for(const market of ["winner","spread","total"]){
     const field=market==="spread"?"home_spread":market==="total"?"total":null;
     const matched=market==="winner"||(stamp(input.row?.dk_quote_kickoff_utc)===stamp(input.game?.date)&&
       Number.isFinite(stamp(input.line?.[field+"_verified_at"]))&&
       stamp(input.row?.[field+"_verified_at_utc"])===stamp(input.line[field+"_verified_at"]));
     if(matched&&exactCounts(input.row?.raw_counts?.[market],market)&&result.simulation.models.regular?.[market])historyMarkets.regular.push(market);
     if(matched&&exactCounts(result.simulation.models.ml?.[market],market))historyMarkets.ml.push(market);
   }
   return root.collegeSim(result,{allowPartial:true,winnerPushLabel:"Equal score draws",nflWinnerDisplay:true,notes,historySport:"NFL",historyKickoff:input.game?.date,historyLocked:result.locked,historyMarkets});
 }
 root.FDNFLGameSimulation={build,render,selected,winnerEstimate,regularWinnerEstimate};
 if(typeof module!=="undefined")module.exports=root.FDNFLGameSimulation;
})(typeof window==="undefined"?globalThis:window);
