(function(root,factory){
  "use strict";
  if(typeof module==="object"&&module.exports)module.exports=factory();
  else root.FDStarterFallback=factory();
})(typeof globalThis!=="undefined"?globalThis:this,function(){
  "use strict";
  const name=v=>String(v||"").normalize("NFKD").replace(/[\u0300-\u036f]/g,"").toLowerCase().replace(/[^a-z0-9]/g,"");
  const id=v=>/^\d+$/.test(String(v||"").trim())?String(v).trim():"";
  const time=v=>typeof v==="number"?v:Date.parse(v||"");
  const market={QB:["passing_yards","player_pass_yds","Passing yards"],RB:["rushing_yards","player_rush_yds","Rushing yards"],WR:["receiving_yards","player_rec_yds","Receiving yards"],TE:["receiving_yards","player_rec_yds","Receiving yards"]};
  const depthTeam=url=>String(url||"").match(/^https:\/\/site\.api\.espn\.com\/apis\/site\/v2\/sports\/football\/nfl\/teams\/(\d+)\/depthcharts(?:[/?#]|$)/i)?.[1]||"";
  function rosterId(payload,s,teamId,canonical,season){
    if(!payload||id(payload.team?.id)!==teamId||canonical(payload.team?.abbreviation)!==canonical(s.team)||Number(payload.season?.year)!==season)return "";
    const list=(Array.isArray(payload.athletes)?payload.athletes:[]).flatMap(g=>Array.isArray(g.items)?g.items:[]);
    const matches=list.filter(p=>name(p.displayName||p.fullName)===name(s.player)&&String(p.position?.abbreviation||"").toUpperCase()===s.position);
    const ids=new Set(matches.map(p=>id(p.id)).filter(Boolean));
    return ids.size===1&&matches.every(p=>id(p.id)===Array.from(ids)[0])?Array.from(ids)[0]:"";
  }
  async function build({starters,existing,roster,gameId,game,quoteIndex,canonical=x=>x,fetchRoster,now=Date.now()}={}){
    const kickoff=time(game?.date),season=Number(String(gameId||"").split("_")[0]),home=canonical(game?.home?.abbr),away=canonical(game?.away?.abbr);
    if(!gameId||!Number.isFinite(kickoff)||!home||!away||home===away||!quoteIndex?.find||!quoteIndex?.team||!quoteIndex?.market)return [];
    const started=now>=kickoff||["in","post"].includes(game.state);
    const sourceRows=(Array.isArray(starters)?starters:[]).filter(s=>{
      const observed=time(s?.status==="confirmed"?s.confirmed_at_utc:s?.observed_at_utc);
      const pos=String(s?.position||"").toUpperCase(), team=canonical(s?.team);
      return s?.game_id===gameId&&Number(s.season)===season&&Number(s.week)===Number(String(gameId).split("_")[1])&&[home,away].includes(team)&&market[pos]&&name(s.player)&&
       (!s.kickoff_utc||time(s.kickoff_utc)===kickoff)&&Number.isFinite(observed)&&observed<=now&&observed<kickoff&&
       (s.status==="projected"&&Number(s.depth_rank)===1&&!!depthTeam(s.source_url)||
        s.status==="confirmed"&&/^https:\/\//i.test(String(s.source_url||"")));
    }).map(s=>({...s,position:String(s.position).toUpperCase()}));
    // A projected chart never overrides a different game-specific confirmed starter.
    const selected=sourceRows.filter(s=>s.status==="confirmed"||!sourceRows.some(t=>t.status==="confirmed"&&canonical(t.team)===canonical(s.team)&&t.position===s.position));
    const unique=new Map(),ambiguous=new Set();
    for(const s of selected){
      const team=canonical(s.team),key=[team,s.position,name(s.player)].join("|");
      if(unique.has(key)&&id(unique.get(key).espn_athlete_id)!==id(s.espn_athlete_id))ambiguous.add(key);
      else unique.set(key,s);
    }
    const all=[...unique.entries()].filter(([k])=>!ambiguous.has(k)).map(([,v])=>v),memo=new Map(),out=[];
    for(const s of all){
      const team=canonical(s.team),opp=team===home?away:home,[stat,marketKey,label]=market[s.position];
      if(s.position==="QB"&&all.filter(x=>x.position==="QB"&&canonical(x.team)===team).length!==1)continue;
      const same=r=>r?.game_id===gameId&&canonical(r.team)===team&&canonical(r.opponent)===opp&&name(r.player)===name(s.player);
      const models=(Array.isArray(existing)?existing:[]).filter(r=>same(r)&&quoteIndex.market(r.market_key||r.stat_key||r.market)===quoteIndex.market(marketKey));
      if(models.some(r=>r.projection!==null&&r.projection!==undefined&&r.projection!==""&&Number.isFinite(Number(r.projection))))continue;
      const owners=(Array.isArray(roster)?roster:[]).filter(same);
      const ownerIds=new Set(owners.map(x=>id(x.espn_athlete_id||x.espn_id)).filter(Boolean));
      const sourceId=id(s.espn_athlete_id);
      if(s.status==="projected"&&s.espn_team_id&&id(s.espn_team_id)!==depthTeam(s.source_url))continue;
      if(ownerIds.size>1||(sourceId&&ownerIds.size===1&&!ownerIds.has(sourceId)))continue;
      let athlete=sourceId||(ownerIds.size===1?[...ownerIds][0]:"");
      const gsis=new Set(owners.map(x=>String(x.player_id||"").trim()).filter(Boolean));
      if(gsis.size>1)continue;
      const q=quoteIndex.find({player:s.player,player_id:gsis.size===1?[...gsis][0]:null,team,opponent:opp,market_key:marketKey},game.date);
      // No alias guesses, post-kick refreshes, or inferred line. The source
      // must have both actual provider and observation clocks for this line.
      const observed=time(q?.observed_at_utc),provider=time(q?.provider_last_update??q?.last_update);
      const quoteTeams=[canonical(quoteIndex.team(q?.home_team)),canonical(quoteIndex.team(q?.away_team))].sort().join("|");
      if(!q||name(q.player)!==name(s.player)||quoteTeams!==[home,away].sort().join("|")||
        quoteIndex.market(q.market_key)!==quoteIndex.market(marketKey)||time(q.commence_time)!==kickoff||
        !(provider<=observed&&observed<kickoff&&observed<=now)||!Number.isFinite(Number(q.line))||Number(q.line)<=0)continue;
      // ESPN roster is queried solely to establish a stable identity for old
      // pregame chart receipts lacking an ID. Never infer starter status from
      // this later roster (including once the game is live).
      if(!athlete&&typeof fetchRoster==="function"){
        const teamId=depthTeam(s.source_url);
        if(teamId){
          if(!memo.has(teamId))memo.set(teamId,Promise.resolve().then(()=>fetchRoster(teamId)).catch(()=>null));
          athlete=rosterId(await memo.get(teamId),s,teamId,canonical,season);
        }
      }
      if(!athlete)continue;
      const fallback={game_id:gameId,team,opponent:opp,player:s.player,position:s.position,player_id:gsis.size===1?[...gsis][0]:null,espn_athlete_id:athlete,
        market:label,stat_key:stat,market_key:marketKey,projection:null,dk_line:Number(q.line),dk_quote_time:new Date(observed).toISOString(),
        dk_quote_stale:!started&&now-observed>3*3600000,starter_status:s.status==="confirmed"?"confirmed_starter":"projected_starter",
        starter_source_url:s.source_url,starter_source:s.source||"pregame source",starter_fallback:true,verified_starter_only:true,
        late_projection_note:"No saved pregame projection — not enough verified pregame player data. No model pick or grade."};
      out.push(fallback);
    }
    return out;
  }
  return {build,rosterId};
});
