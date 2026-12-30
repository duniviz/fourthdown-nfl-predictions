/* Research-card display only; never modifies official forecasts or picks. */
(function(root){
 'use strict';
 const base=['ridge','random_forest','gradient_boosting','xgboost'];
 const algorithms=new Set(base.flatMap(name=>[name,name+'_recent',name+'_form',name+'_form_recent']));
 function create(rotation,live,players,counts,now=Date.now()){
  const valid=rotation&&rotation.research_only===true&&Number(rotation.season)===Number(live?.season)&&Number(rotation.week)===Number(live?.week)&&rotation.forecast_generated_at_utc===live?.generated_at_utc;
  const stamp=Date.parse(rotation?.generated_at_utc||'');
  if(!valid||!Number.isFinite(stamp)||stamp>now||now-stamp>120*3600000)return ()=>null;
  const byKey=new Map();
  for(const row of rotation.candidates||[]){
   const key=[row.game_id,row.player_id,row.market].join('|');
   if(byKey.has(key))byKey.set(key,null);else byKey.set(key,row);
  }
  return (game,player,market)=>{
   const row=byKey.get([game,player,market].join('|'));
   if(!row||Date.parse(row.kickoff_utc)<=now)return null;
   const d=row.selected;
   const expanded=d?.model==='research_efficiency_ridge_v1';
   const combined=d?.model==='combined_total_v1';
   if(expanded){
    const proof=row.expanded_margin_source;
    if(player!=='GAME'||market!=='game_margin_home'||d.reason!=='approved_expanded_margin'||!proof||
       !Number.isInteger(d.samples)||d.samples<150||proof.training_rows!==d.samples||
       proof.game_id!==game||Date.parse(proof.kickoff_utc)!==Date.parse(row.kickoff_utc)||
       proof.projected_margin_home!==row.predictions?.[d.model])return null;
   }else if(combined){
    const proof=row.combined_total_source, adv=proof?.advanced, ppp=proof?.ppp_input, raw=proof?.raw_value, g=proof?.game;
    const forecast=Date.parse(row.source_forecast_at_utc||''), batch=Date.parse(row.generated_at_utc||''),kick=Date.parse(row.kickoff_utc||'');
    const gen=Date.parse(adv?.generated_at_utc||''),pub=Date.parse(adv?.published_at_utc||'');
    if(player!=='GAME'||market!=='game_total'||d.reason!=='approved_combined_total'||!g||!adv||!ppp||
       g.game_id!==game||adv.game_id!==game||ppp.game_id!==game||g.kickoff_utc!==row.kickoff_utc||
       adv.kickoff_utc!==row.kickoff_utc||ppp.kickoff_utc!==row.kickoff_utc||
       g.home!==adv.home||g.away!==adv.away||g.home!==ppp.home||g.away!==ppp.away||
       Number(g.season)!==Number(live.season)||Number(g.week)!==Number(live.week)||
       forecast!==Date.parse(live.generated_at_utc)||forecast!==Date.parse(ppp.source_forecast_at_utc)||
       !(gen<=pub&&pub<=forecast&&forecast<=batch&&batch<=kick-30*60000)||
       !Number.isInteger(d.samples)||d.samples<200||d.samples!==adv.training_games||
       JSON.stringify(adv.trained_before)!==JSON.stringify([Number(live.season),Number(live.week)])||
       ![raw,ppp.candidate_total,adv.model_total].every(v=>typeof v==='number'&&Number.isFinite(v)&&v>0&&v<100)||
       row.predictions?.[proof.prior_model]!==raw||
       !['current',...base].includes(proof.prior_model))return null;
    const center=Math.round(raw*100)/100, method=proof.method||"combined_scoring";
    let target=(ppp.candidate_total+adv.model_total)/2, expected;
    if(method==="base")expected=raw;
    else if(method==="points_per_play")target=ppp.candidate_total;
    else if(method==="advanced_scoring")target=adv.model_total;
    else if(method==="recent_combined"){
      if(typeof adv.recent_model_total!=="number"||!Number.isFinite(adv.recent_model_total))return null;
      target=(ppp.candidate_total+adv.recent_model_total)/2;
    }else if(method==="recent_bias"){
      const pairs=proof.recent_pairs||[],ids=new Set();let sum=0,weight=0,n=0;
      for(const [id,m,a] of pairs){
        if(ids.has(id)||![m,a].every(v=>typeof v==="number"&&Number.isFinite(v)))return null;ids.add(id);
        const bits=id.split("_"),age=(Number(live.season)-Number(bits[0]))*18+Number(live.week)-Number(bits[1])-1;
        if(age>=0&&age<6){const w=.85**age;weight+=w;sum+=w*(a-m);n++;}
      }
      if(n<8)return null;
      expected=center+Math.max(-4,Math.min(4,sum/(weight+12)));
    }else if(method!=="combined_scoring")return null;
    if(expected===undefined)expected=center+Math.max(-4,Math.min(4,.5*(target-center)));
    if(Math.abs(row.predictions?.[d.model]-expected)>.016)return null;
   }else if(!d||!(algorithms.has(d.model)||d.model==='current'&&(player==='GAME'||!String(market).startsWith('player_')))||!Number.isInteger(d.samples)||d.samples<(player==='GAME'?4:10))return null;
   if(player!=='GAME'){
    const count=String(market).startsWith('player_');
    if(count ? rotation.count_generated_at_utc!==counts?.generated_at_utc : rotation.player_generated_at_utc!==players?.generated_at_utc)return null;
   }
   const v=row.predictions?.[d.model];
   if(typeof v!=='number'||!Number.isFinite(v))return null;
   return {candidate:v,active:false,research_only:true,variant:d.model,comparison_week:d.week,comparison_range:d.comparison_range,comparison_season:d.season,samples:d.samples,...(combined?{base_total:row.combined_total_source.raw_value}: {})};
  };
 }
 root.FDMlRotation={create};
 if(typeof module!=='undefined')module.exports={create};
})(typeof window==='undefined'?globalThis:window);
