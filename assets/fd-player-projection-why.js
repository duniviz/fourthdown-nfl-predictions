(function(root,factory){
  "use strict";
  if(typeof module==="object"&&module.exports)module.exports=factory();
  else root.FDPlayerProjectionWhy=factory();
})(typeof globalThis!=="undefined"?globalThis:this,function(){
  "use strict";
  const number=v=>v===null||v===undefined||v===""||typeof v==="boolean"||!Number.isFinite(Number(v))?null:Number(v);
  const stamp=v=>Date.parse(v||"");
  const fmt=v=>Number.isInteger(v)?String(v):v.toFixed(1);
  const fmtRate=v=>Number.isInteger(v)?String(v):v.toFixed(2);
  const signed=v=>v>0?"+"+fmt(v):fmt(v);
  const factor=v=>number(v)!==null&&Number(v)>0&&Number(v)<=4?Number(v):null;
  const esc=v=>String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;","\"":"&quot;","'":"&#39;"}[c]));
  const marketMap={
    passing_yards:["player_pass_yds","passing yards","passing yards"],
    rushing_yards:["player_rush_yds","rushing yards","rushing yards"],
    receiving_yards:["player_rec_yds","receiving yards","receiving yards"],
    player_pass_completions:["player_pass_completions","completions","completions"],
    player_rush_attempts:["player_rush_attempts","rush attempts","rush attempts"],
    player_receptions:["player_receptions","receptions","receptions"]
  };
  const positions={QB:"quarterbacks",RB:"running backs",WR:"wide receivers",TE:"tight ends",FB:"fullbacks"};
  const featureNames={snap:"playing time",ngs:"Next Gen Stats",workload:"workload",matchup:"matchup data",pfr_new:"player tracking stats",situational:"situational stats"};
  const marketKey=r=>marketMap[r?.stat_key]?r.stat_key:Object.keys(marketMap).find(k=>marketMap[k][0]===r?.market_key);
  const phrase=arr=>arr.length<2?arr.join(""):arr.length===2?arr.join(" and "):arr.slice(0,-1).join(", ")+" and "+arr.at(-1);
  function build(input){
    const {row,gameId,game,feedAt,recentFeed,defensiveFeed,supplement,canonical=x=>x,now=Date.now()}=input||{};
    const identity=String(gameId||"").match(/^(20\d{2})_(\d{1,2})_[A-Z]+_[A-Z]+$/),kickoff=stamp(game?.date),season=Number(identity?.[1]),week=Number(identity?.[2]);
    const key=marketKey(row),market=marketMap[key],projection=number(row?.projection);
    if(!identity||!market||projection===null||projection<0||!row?.player_id||row.game_id!==gameId||
       !Number.isFinite(kickoff))return null;
    const team=canonical(row.team),opp=canonical(row.opponent),home=canonical(game.home?.abbr),away=canonical(game.away?.abbr);
    if(!team||!opp||!((team===home&&opp===away)||(team===away&&opp===home)))return null;
    // For both live and final games the row must come from an explicitly pre-kickoff capture.
    // Upcoming rows use their own projection feed's timestamp; never substitute a current feed for an archive.
    const started=now>=kickoff||["in","post"].includes(game.state);
    const captured=stamp(started?row.forecast_captured_at_utc:feedAt);
    if(!(captured<kickoff&&captured<=now))return null;
    const data={...row};
    const other=supplement?.row,otherAt=stamp(supplement?.feedAt);
    if(started&&other&&other.game_id===gameId&&other.player_id===row.player_id&&marketKey(other)===key&&canonical(other.team)===team&&canonical(other.opponent)===opp&&
       otherAt<=captured&&otherAt<kickoff&&Math.abs((number(other.projection)??Infinity)-projection)<0.05){
      // Only fill omitted model inputs from a compatible, earlier pregame version.
      // Never replace the archived projection, market, or selected ML candidate.
      for(const f of ["position","last_5","last_5_avg","last_3_avg","last_5_opportunities_avg","opportunity_type","expected_opportunities","expected_yards_per_opportunity","role_share","opponent_adjustment","opponent_adjustment_basis","game_script_adjustment","opponent_position_context","games_used","base_projection","defense_factor","workload_factor","recent_5_avg","last_week_used","method","qb_replacement_trial","calibration_bias_yards","team_scoring_context"]){
        if(data[f]===null||data[f]===undefined)data[f]=other[f];
      }
    }
    const out={recent:null,model:[],defense:null,ml:null,note:null,scouting:[]};
    const unit=market[1],seasonWeek=Number(recentFeed?.through_week),recentStamp=stamp(recentFeed?.updated_at_utc);
    const modelHistory=Array.isArray(data.last_5)&&data.last_5.length>=1&&data.last_5.length<=5&&data.last_5.every(x=>number(x)!==null&&(key==="rushing_yards"||key==="receiving_yards"||number(x)>=0))?
      data.last_5.map(Number):null;
    if(modelHistory){
      const mean=modelHistory.reduce((a,b)=>a+b,0)/modelHistory.length,stored=number(data.last_5_avg);
      const avg=stored!==null&&Math.abs(stored-mean)<0.06?stored:mean;
      out.recent={values:modelHistory,avg,source:"Model's recent game history",label:"Last "+modelHistory.length+" games",sentence:"He’s averaged "+fmt(avg)+" "+unit+" across these "+modelHistory.length+" games."};
    }else{
      const recorded=number(data.recent_5_avg??data.last_5_avg);
      const games=recentFeed?.players?.[row.player_id+"|"+market[0]]?.games;
      const recentValid=recentFeed?.source==="ESPN final box scores"&&Number(recentFeed.season)===season&&Number.isInteger(seasonWeek)&&seasonWeek<week&&recentStamp<kickoff&&recentStamp<=now;
      const values=recentValid&&Array.isArray(games)&&games.length&&games.length<=5&&games.every(g=>Number.isInteger(g.week)&&g.week>0&&g.week<=seasonWeek&&g.week<week&&number(g.actual)!==null&&(key==="rushing_yards"||key==="receiving_yards"||number(g.actual)>=0))&&new Set(games.map(g=>g.week)).size===games.length?
        [...games].sort((a,b)=>a.week-b.week).map(g=>Number(g.actual)):null;
      if(recorded!==null&&recorded>=0)out.model.push("Our Model’s recorded recent average is "+fmt(recorded)+" "+unit+".");
      if(values){const avg=values.reduce((a,b)=>a+b,0)/values.length;
        out.recent={values,avg,source:"ESPN final stat logs (context)",label:"Last "+values.length+" available games",sentence:"He’s averaged "+fmt(avg)+" "+unit+" in these "+values.length+" completed games."};}
    }
    const n=number(data.expected_opportunities),eff=number(data.expected_yards_per_opportunity),type=String(data.opportunity_type||"");
    const isYard=["passing_yards","rushing_yards","receiving_yards"].includes(key);
    if(isYard&&n!==null&&n>=0&&["attempts","targets","carries"].includes(type)){
      const last=number(data.last_5_opportunities_avg);
      const per=type==="attempts"?"attempt":type==="targets"?"target":"carry";
      out.model.push("Our Model expects about "+fmt(n)+" "+type+(last!==null&&last>=0?" (recent average "+fmt(last)+")":"")+(!data.qb_replacement_trial&&eff!==null&&eff>=0?" at "+fmtRate(eff)+" yards per "+per: "")+".");
    }
    const base=number(data.base_projection);
    const df=factor(data.defense_factor),wf=factor(data.workload_factor);
    if(!isYard&&base!==null&&base>=0){const factors=[];
      if(df!==null&&Math.abs(df-1)>=0.005)factors.push("opponent "+signed(100*(df-1))+"%");
      if(wf!==null&&Math.abs(wf-1)>=0.005)factors.push("workload "+signed(100*(wf-1))+"%");
      out.model.push("Starts at "+fmt(base)+" "+unit+(factors.length?", then applies "+phrase(factors)+" adjustments.":"."));
    }
    if(isYard){
      const adj=factor(data.opponent_adjustment),script=factor(data.game_script_adjustment),adjustments=[];
      if(adj!==null&&Math.abs(adj-1)>=0.005)adjustments.push((data.opponent_adjustment_basis==="position_market"?"position-group defense":"opponent defense")+" "+signed(100*(adj-1))+"%");
      if(script!==null&&Math.abs(script-1)>=0.005)adjustments.push("game situation "+signed(100*(script-1))+"%");
      if(adjustments.length)out.model.push("Saved adjustments: "+phrase(adjustments)+".");
      const bias=number(data.calibration_bias_yards);
      if(bias!==null&&Math.abs(bias)>=0.05)out.model.push("Previous model errors also adjust this estimate by "+signed(bias)+" yards.");
      const trial=data.qb_replacement_trial;
      if(trial&&number(trial.history_games)!==null)out.model.push("A replacement-quarterback estimate uses "+fmt(Number(trial.history_games))+" earlier full-game appearances.");
      else if(typeof data.method==="string"&&data.method.includes("recency-weighted player efficiency"))out.model.push("The model weighs recent games more heavily, but also uses season-long performance, so the projection is not simply the last-five average.");
    }
    const scoreContext=data.team_scoring_context;
    if(scoreContext?.version==="team-score-link-v1"&&stamp(scoreContext.source_forecast_at_utc)<kickoff&&stamp(scoreContext.source_forecast_at_utc)<=captured&&stamp(scoreContext.source_forecast_at_utc)<=now&&stamp(scoreContext.kickoff_utc)===kickoff){
      const base=number(scoreContext.base_projection),updated=number(scoreContext.adjusted_projection),points=number(scoreContext.team_projected_points);
      if(base!==null&&updated!==null&&points!==null&&Math.abs(updated-projection)<.05&&Math.abs(updated-base)>=.05)
        out.model.push("The team's projected "+fmt(points)+" points and expected volume shift this estimate from "+fmt(base)+" to "+fmt(updated)+" "+unit+".");
    }
    const role=number(data.role_share);
    if(isYard&&role!==null&&role>0&&role<=1&&["targets","carries"].includes(type))
      out.model.push("Estimated share of his team’s "+type+": "+fmt(role*100)+"%.");
    const pos=String(data.position||"").toUpperCase(),group=positions[pos];
    // The embedded context belongs to this exact pregame row. A separately
    // published context is allowed only if it was already published before this game.
    const embedded=data.opponent_position_context;
    const detailKey=season+"|"+week+"|"+opp+"|"+pos+"|"+key;
    const independent=defensiveFeed?.source==="nflverse"&&Number(defensiveFeed.season)===season&&stamp(defensiveFeed.generated_at_utc)<kickoff&&stamp(defensiveFeed.generated_at_utc)<=now?
       defensiveFeed.contexts?.[detailKey]:null;
    const verifiedEmbedded=embedded?.position===pos&&embedded?.stat_key===key?embedded:null;
    const context=verifiedEmbedded||independent;
    const avg=number(context?.season_allowed_per_game),last=number(context?.last_5_allowed_per_game),games=number(context?.games),lastGames=number(context?.last_5_games),rank=number(context?.rank),ranked=number(context?.ranked_teams);
    if(group&&avg!==null&&avg>=0&&Number.isInteger(games)&&games>0&&games<week){
      const ranking=Number.isInteger(rank)&&Number.isInteger(ranked)&&rank>=1&&rank<=ranked&&ranked<=32?
        " (rank "+rank+" of "+ranked+" for fewest allowed)":"";
      out.defense={sentence:opp+" allows "+fmt(avg)+" "+unit+" to opposing "+group+" per game across "+games+" games"+ranking+".",
        recent:last!==null&&last>=0&&Number.isInteger(lastGames)&&lastGames>0&&lastGames<=Math.min(5,games)?
          "Last "+lastGames+": "+fmt(last)+" per game.":"",source:verifiedEmbedded?"Saved opponent data":"nflverse pregame matchup data"};
    }
    // A scouting read is descriptive, not a new projection or calibrated recommendation.
    // Only compare prior actuals with the supplied pregame quote, never current/live odds.
    const playerName=typeof data.player==="string"&&data.player.trim()?data.player.trim():"This player";
    const shortName=playerName==="This player"?playerName:playerName.split(/\s+/).at(-1).replace(/^(Jr\.|Sr\.|II|III|IV)$/,"")||playerName;
    if(out.defense){
      const full=ranked===32&&Number.isInteger(rank)&&rank>=1&&rank<=ranked;
      const ordinal=v=>v+(v%100>=11&&v%100<=13?"th":v%10===1?"st":v%10===2?"nd":v%10===3?"rd":"th");
      const countText=key.includes("yards")?"combined "+unit:unit;
      const positionText=countText+" to "+group+" per game";
      let detail=full&&rank>=25?opp+" has allowed the "+(rank===32?"most":rank===31?"second-most":ordinal(33-rank)+"-most")+" "+unit+" to "+group+" ("+fmt(avg)+" per game).":
        full&&rank<=8?opp+" ranks "+ordinal(rank)+" for fewest "+unit+" allowed to "+group+" ("+fmt(avg)+" per game).":
        opp+" allows "+fmt(avg)+" "+positionText+".";
      if(Number.isInteger(lastGames)&&lastGames>0&&lastGames<=Math.min(games,5)&&last!==null&&last>=0&&Math.abs(last-avg)>=Math.max(1,avg*.15))
        detail+=" That has "+(last>avg?"risen":"fallen")+" to "+fmt(last)+" per game across its last "+lastGames+".";
      if(full&&rank>=25&&last!==null&&last>avg&&lastGames>=3)detail+=" That is a favorable matchup on paper, though the yards are shared across the position group.";
      else if(full&&rank<=8)detail+=" That is a tougher matchup for this market on paper.";
      out.scouting.push(detail);
    }
    const savedLine=number(row.dk_line);
    if(out.recent&&savedLine!==null&&savedLine>=0){
      const values=out.recent.values,above=values.filter(v=>v>savedLine).length,below=values.filter(v=>v<savedLine).length,equal=values.length-above-below;
      out.scouting.push(shortName+" recorded more than the saved "+fmt(savedLine)+" line in "+above+" of "+values.length+" recent games and less in "+below+(equal?"; "+equal+" exactly matched it":"")+". These are actual results against this line, not past betting results.");
    }
    if(isYard&&n!==null&&n>=0&&["attempts","targets","carries"].includes(type)){
      const recentVolume=number(data.last_5_opportunities_avg);
      if(recentVolume!==null&&recentVolume>=0&&Math.abs(n-recentVolume)>=Math.max(1,recentVolume*.1))
        out.scouting.push("The forecast expects "+fmt(n)+" "+type+" versus his recent "+fmt(recentVolume)+" average. "+(n>recentVolume?"More":"Fewer")+" opportunities "+(n>recentVolume?"could raise":"could limit")+" his yardage even if efficiency stays similar.");
    }
    const ml=row.player_ml_shadow,mlCandidate=number(ml?.candidate);
    if(mlCandidate!==null&&mlCandidate>=0){
      const features=Array.isArray(ml?.features_used)?[...new Set(ml.features_used.map(f=>featureNames[f]).filter(Boolean))]:[];
      const advanced=ml?.family==="free-nfl-advanced-ridge-v1";
      out.ml=advanced?"ML starts from Our Model’s forecast and recent player performance, then adds other matchup and volume information"+(features.length?", including "+phrase(features):"")+". Individual contributions aren’t saved.":features.length?"The ML estimate also uses "+phrase(features)+". Individual contributions aren’t saved.":"The ML estimate is separate; individual input contributions aren’t saved for this forecast.";
    }
    if(!out.recent&&!out.model.length&&!out.defense&&!out.ml)return null;
    return out;
  }
  function render(input){
    const d=build(input);
    if(!d)return '<details class="fd-prop-why"><summary>Why this projection?</summary><p>Not enough verified pregame context was saved for this forecast.</p></details>';
    const b=(heading,body)=>'<div class="fd-why-block"><strong>'+esc(heading)+'</strong>'+body+'</div>';
    let html="";
    if(d.scouting.length)html+=b("What stands out",d.scouting.map(s=>'<p>'+esc(s)+'</p>').join(""));
    if(d.recent)html+=b(d.recent.label,'<div class="fd-why-values" aria-label="'+esc(d.recent.label)+': '+d.recent.values.map(fmt).join(", ")+'">'+d.recent.values.map(v=>'<b>'+fmt(v)+'</b>').join("")+'</div><p>'+esc(d.recent.sentence)+'</p><small>'+esc(d.recent.source)+'</small>');
    if(d.model.length)html+=b("How Our Model got there",d.model.map(s=>'<p>'+esc(s)+'</p>').join(""));
    if(d.defense)html+='<details class="fd-why-block"><summary>Opponent data and source</summary><p>'+esc(d.defense.sentence)+(d.defense.recent?' '+esc(d.defense.recent):'')+'</p><small>'+esc(d.defense.source)+'; this is matchup context, not a separately measured effect.</small></details>';
    if(d.ml)html+=b("Machine learning",'<p>'+esc(d.ml)+'</p>');
    return '<details class="fd-prop-why"><summary>Why this projection?</summary>'+html+'</details>';
  }
  return {build,render};
});
