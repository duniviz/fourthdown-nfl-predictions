/* Descriptive historical comparisons, never part of the forecast or grading. */
(function(root){
  'use strict';
  const esc=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const canon=x=>({LA:'LAR',STL:'LAR',JAC:'JAX',WSH:'WAS',SD:'LAC',OAK:'LV'}[String(x||'').toUpperCase()]||String(x||'').toUpperCase());
  const labels={passing_yards:'passing yards',rushing_yards:'rushing yards',receiving_yards:'receiving yards',player_pass_completions:'completions',player_pass_attempts:'pass attempts',player_rush_attempts:'carries',player_receptions:'receptions'};
  const marketAlias={player_pass_yds:'passing_yards',player_rush_yds:'rushing_yards',player_rec_yds:'receiving_yards',completions:'player_pass_completions',attempts:'player_pass_attempts',carries:'player_rush_attempts',receptions:'player_receptions'};
  const n=x=>typeof x==='number'&&Number.isFinite(x);
  const fmt=x=>n(x)?x.toFixed(1).replace(/\.0$/,''):'';
  const mk=x=>marketAlias[x]||x;
  const validSample=(x,week)=>x&&Number.isInteger(x.games)&&x.games>=3&&x.games<=5&&n(x.average)&&Array.isArray(x.examples)&&x.examples.length===x.games&&x.examples.every(e=>n(e.value)&&Number.isInteger(e.week)&&e.week>0&&e.week<week)&&Math.abs(x.average-x.examples.reduce((a,e)=>a+e.value,0)/x.games)<.11;
  function match(report,p,g,now=Date.now()){
    if(!report||report.schema_version!==1||report.source!=='nflverse'||!p||g?.state!=='pre')return null;
    const r=report.games?.[p.game_id],t=Date.parse(p.kickoff_utc||g.date),rt=Date.parse(r?.kickoff_utc),gt=Date.parse(g.date),generated=Date.parse(report.generated_at_utc);
    if(!r||!Number.isFinite(t)||!Number.isFinite(rt)||!Number.isFinite(gt)||!Number.isFinite(generated)||Math.abs(t-rt)>60000||Math.abs(gt-rt)>60000||generated>=rt||generated>now||now>=rt||now-generated>4*86400000)return null;
    if(canon(p.home)!==canon(r.home)||canon(p.away)!==canon(r.away)||canon(g.home?.abbr)!==canon(r.home)||canon(g.away?.abbr)!==canon(r.away)||Number(p.week)!==r.week||Number(p.season)!==report.season)return null;
    return r;
  }
  function playerRecord(r,x){
    const player=r?.players?.[String(x?.player_id||'')];
    if(!player||canon(player.team)!==canon(x.team))return null;
    const market=mk(x.stat_key||x.market_key),context=player.markets?.[market];
    if(!labels[market]||!context||(!validSample(context.similar_defenses,r.week)&&!validSample(context.similar_players,r.week)))return null;
    return {player,market,context};
  }
  function playerText(record,r,line){
    if(!record)return '';
    const {player,market,context}=record,opp=canon(player.team)===canon(r.home)?canon(r.away):canon(r.home);
    const own=context.similar_defenses,peers=context.similar_players;
    const parts=[];
    if(validSample(own,r.week)){
      let phrase=player.name+" averaged "+fmt(own.average)+" "+labels[market]+" in "+own.games+" games vs similar defenses";
      if(n(line))phrase+=" ("+own.examples.filter(e=>e.value>line).length+" above, "+own.examples.filter(e=>e.value<line).length+" below the saved "+fmt(line)+" line"+(own.examples.some(e=>e.value===line)?", "+own.examples.filter(e=>e.value===line).length+" equal":"")+")";
      parts.push(phrase);
    }
    if(validSample(peers,r.week))parts.push((parts.length?'similar':'Similar')+' '+({RB:'running backs',QB:'quarterbacks',WR:'wide receivers',TE:'tight ends',FB:'fullbacks'}[player.position]||'players')+' averaged '+fmt(peers.average)+' '+labels[market]+' vs '+opp+' ('+peers.games+' games)');
    return parts.join('; ')+'.';
  }
  function renderPlayer(r,x){
    const rec=playerRecord(r,x);if(!rec)return '';
    const c=rec.context,own=c.similar_defenses,peer=c.similar_players;
    const evidence=[];
    if(validSample(own,r.week))evidence.push('Own matchups: '+own.examples.map(e=>esc('W'+e.week+' '+e.opponent+' '+fmt(e.value))).join(' · '));
    if(validSample(peer,r.week))evidence.push('Comparable players: '+peer.examples.map(e=>esc(e.player+' '+fmt(e.value)+' (W'+e.week+')')).join(' · '));
    const line=x?.dk_line!==null&&x?.dk_line!==undefined&&x.dk_line!==""&&Number.isFinite(Number(x.dk_line))?Number(x.dk_line):null;
    const copy=playerText(rec,r,line);
    return '<div class="fd-similar-player"><strong>Similar matchups</strong><p>'+esc(copy.charAt(0).toUpperCase()+copy.slice(1))+'</p><details><summary>Comparable games</summary><small>'+evidence.join('<br>')+'</small></details></div>';
  }
  function render(r,props=[],options={}){
    if(!r)return '';
    const rows=[r.away,r.home].map(t=>{
      const a=r.teams?.[t];if(!a||!Number.isInteger(a.games)||a.games<3||a.games>5||!n(a.pf)||!n(a.pa)||!n(a.wins)||!n(a.losses)||!n(a.ties)||a.wins+a.losses+a.ties!==a.games||!Array.isArray(a.examples)||a.examples.length!==a.games)return '';
      const validTotal=n(options.total)&&options.total>0&&a.examples.every(e=>n(e.pf)&&e.pf>=0&&n(e.pa)&&e.pa>=0&&e.week<r.week);
      const above=validTotal?a.examples.filter(e=>e.pf+e.pa>options.total).length:null;
      const equal=validTotal?a.examples.filter(e=>e.pf+e.pa===options.total).length:0;
      const lineComparison=validTotal?'<p><b>'+above+'/'+a.games+'</b> above today’s '+fmt(options.total)+' total'+(equal?' · '+equal+' exactly at the line':'')+'</p>':'';
      return '<div class="fd-similar-team-head"><b>'+esc(t)+'</b><span class="fd-similar-record">'+a.wins+'–'+a.losses+(a.ties?'–'+a.ties:'')+' <small>in '+a.games+' games</small></span></div><div class="fd-similar-team-points"><span><b>'+fmt(a.pf)+'</b> scored</span><span><b>'+fmt(a.pa)+'</b> allowed</span></div>'+lineComparison+'<details><summary>Matches</summary><small>'+a.examples.map(e=>esc(e.opponent+' '+fmt(e.pf)+'–'+fmt(e.pa))).join(' · ')+'</small></details>';
    }).filter(Boolean);
    // One primary yardage player per club, preferring RB/WR workloads (not model edge).
    const candidates=props.filter(x=>['rushing_yards','receiving_yards','passing_yards'].includes(mk(x.stat_key))&&n(Number(x.projection))&&Number(x.projection)>0).map(x=>playerRecord(r,x)).filter(Boolean);
    const picks=[];
    for(const t of [r.away,r.home]){
      const options=candidates.filter(x=>canon(x.player.team)===canon(t)).sort((a,b)=>{
        const rank=x=>x.market==='passing_yards'?0:1;
        return rank(b)-rank(a)||(Number(b.context.prior_workload)||0)-(Number(a.context.prior_workload)||0);
      });
      if(options.length)picks.push(options[0]);
    }
    if(!rows.length&&!picks.length)return '';
    const playerBars=x=>{
      const opp=canon(x.player.team)===canon(r.home)?canon(r.away):canon(r.home);
      const samples=[['Vs similar defenses',x.context.similar_defenses],['Similar '+x.player.position+'s vs '+opp,x.context.similar_players]].filter(([,v])=>validSample(v,r.week));
      const max=Math.max(1,...samples.map(([,v])=>Math.max(0,v.average)));
      return '<article class="fd-similar-athlete"><div class="fd-similar-athlete-title"><b>'+esc(x.player.name)+'</b><small>'+esc(labels[x.market])+' / game</small></div>'+samples.map(([label,v],i)=>'<div class="fd-similar-bar"><span>'+esc(label)+' <small>('+v.games+')</small></span><b>'+fmt(v.average)+'</b><i aria-hidden="true"><em class="'+(i?'fd-similar-peer':'')+'" style="width:'+Math.max(0,Math.min(100,100*v.average/max)).toFixed(1)+'%"></em></i></div>').join('')+'</article>';
    };
    return '<section class="fd-modal-section fd-similar-context" aria-label="Similar matchups"><div class="fd-similar-heading"><h3>Similar matchups</h3><span>RECENT HISTORY</span></div>'+
      (rows.length?'<div class="fd-similar-grid">'+rows.map(x=>'<div class="fd-similar-row">'+x+'</div>').join('')+'</div>':'')+
      (picks.length?'<div class="fd-similar-keyplayers"><h4>Players to watch</h4><div class="fd-similar-grid">'+picks.map(playerBars).join('')+'</div></div>':'')+
      '<small>Prior completed games only. Opponents matched by efficiency and pace; player defenses by efficiency and positional yards allowed, peers by workload. Small samples; today’s total is a comparison with prior actual scores, not a historical bet record.</small></section>';
  }
  function keyContext(p,g,weather,weatherAt,starterFeed,now=Date.now()){
    const kick=Date.parse(g?.date),validAt=x=>Number.isFinite(Date.parse(x))&&Date.parse(x)<=now&&Date.parse(x)<kick;
    if(g?.state!=='pre'||!Number.isFinite(kick)||now>=kick||Date.parse(p?.kickoff_utc)!==kick)return '';
    const notes=[];
    if(weather&&!weather.indoor&&validAt(weatherAt)){
      const conditions=[];
      if(n(weather.wind)&&weather.wind>=15)conditions.push(Math.round(weather.wind)+' mph wind');
      if(n(weather.precip)&&weather.precip>=50&&(weather.rain||weather.snow))conditions.push(Math.round(weather.precip)+'% chance of '+(weather.snow?'snow':'rain'));
      if(n(weather.temp)&&weather.temp<32)conditions.push(Math.round(weather.temp)+'°F');
      if(conditions.length)notes.push('Weather: '+conditions.join(' · ')+'. Context only; not a live weather adjustment.');
    }
    for(const t of [p.away,p.home]){
      const a=p.qb_starter_adjustments?.[t];
      if(!a||!['experimental_incoming_qb_adjustment','incoming_starter_insufficient_prior_games'].includes(a.status))continue;
      const q=(starterFeed?.starters||[]).filter(x=>x.game_id===p.game_id&&canon(x.team)===canon(t)&&x.position==='QB'&&((x.status==='confirmed'&&validAt(x.confirmed_at_utc))||(x.status==='projected'&&x.depth_rank===1&&validAt(x.observed_at_utc)))).sort((a,b)=>(b.status==='confirmed')-(a.status==='confirmed')||Date.parse(b.confirmed_at_utc||b.observed_at_utc)-Date.parse(a.confirmed_at_utc||a.observed_at_utc))[0];
      const label=q&&typeof q.player==='string'?q.player+' ('+q.status+')':'incoming QB';
      notes.push(t+': '+label+'. '+(a.status==='incoming_starter_insufficient_prior_games'?'Limited prior NFL data; no numeric starter adjustment.':'The forecast contains a low-confidence incoming-QB adjustment.'));
    }
    return notes.length?'<section class="fd-similar-context" aria-label="Game-day factors"><h3>Game-day factors</h3>'+notes.map(x=>'<p>'+esc(x)+'</p>').join('')+'</section>':'';
  }
  const api={match,render,renderPlayer,playerRecord,keyContext};
  if(typeof module!=='undefined'&&module.exports)module.exports=api;
  root.FDSimilarMatchups=api;
})(typeof window!=='undefined'?window:globalThis);
