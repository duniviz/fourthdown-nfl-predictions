/* Compact live scoreboard that opens the existing matchup detail view. */
function scoreboardStatus(state){
  const live = Number(state && state.live) || 0;
  const upcoming = Number(state && state.upcoming) || 0;
  const finals = Number(state && state.finals) || 0;
  const feed = state && state.feed || 'loading';
  const forecastFallback = !!(state && state.forecastFallback);
  if (feed === 'failed') {
    return forecastFallback
      ? 'Live scores are unavailable · Showing upcoming matchups with published projections.'
      : 'Live scores are unavailable.';
  }
  if ((feed === 'loading' || !feed) && !live && !upcoming && !finals) return 'Loading live games…';
  if (live) return live + ' game' + (live === 1 ? '' : 's') + ' in progress · Scores refresh with the live scoreboard feed.';
  if (upcoming && !forecastFallback) return 'No games in progress · Showing the next kickoffs.';
  if (finals) return 'No games in progress · Latest finals shown.';
  if (forecastFallback) return 'No games in progress · Showing the next published kickoff.';
  return 'No live or upcoming games.';
}
// The scoreboard shows rounded model averages, not gradeable picks or live scores.
function scoreboardProjectedPair(projection, away, home) {
  if (!projection) return null;
  const normalized = code => {
    const upper = String(code || '').toUpperCase();
    return ({JAX:'JAC',LA:'LAR',WSH:'WAS'})[upper] || upper;
  };
  const values = [projection.projected_away_score, projection.projected_home_score];
  if (!values.every(n => n !== null && n !== undefined && n !== '' && Number.isFinite(Number(n)))) return null;
  const teams = [normalized(away), normalized(home)], row = [normalized(projection.away), normalized(projection.home)];
  if (!teams.every(Boolean)) return null;
  const pair = values.map(x => Math.max(0, Math.round(Number(x))));
  if (teams[0] === row[0] && teams[1] === row[1]) return pair;
  return teams[0] === row[1] && teams[1] === row[0] ? pair.reverse() : null;
}
(()=>{
 if(typeof document==='undefined') return;
 const root=document.getElementById('fd-slate-pulse');
 if(!root)return;
 const allGamesToggle=root.querySelector('.fd-live-board-head>a');
 const fullScoreboard=document.getElementById('scoreboard');
 let showAllGames=false;
 if(allGamesToggle&&fullScoreboard){
  fullScoreboard.hidden=true;
  allGamesToggle.setAttribute('aria-controls','fd-live-board-cards');
  allGamesToggle.setAttribute('aria-expanded','false');
  allGamesToggle.addEventListener('click',event=>{
   event.preventDefault();
   if(favorite?.isFiltered()){favorite.clearFilter();showAllGames=true;}else showAllGames=!showAllGames;
   allGamesToggle.setAttribute('aria-expanded',String(showAllGames));
   allGamesToggle.innerHTML=showAllGames?'Show fewer <span aria-hidden="true">↗</span>':'All games <span aria-hidden="true">↗</span>';
   render();
  });
  const syncLegacyScoreboard=()=>{if(location.hash==='#scoreboard')fullScoreboard.hidden=false;};
  window.addEventListener('hashchange',syncLegacyScoreboard);
  syncLegacyScoreboard();
 }
 const $=id=>root.querySelector('#'+id);
 const esc=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const aliases={JAX:'JAC',LA:'LAR',WSH:'WAS'};
 const canon=x=>aliases[String(x||'').toUpperCase()]||String(x||'').toUpperCase();
 const n=x=>x!==null&&x!==undefined&&x!==''&&Number.isFinite(Number(x));
 const teamLogo=t=>'https://a.espncdn.com/i/teamlogos/nfl/500/'+encodeURIComponent(canon(t).toLowerCase())+'.png';
 const teamMarkup=(team,score,showScore)=>'<div class="fd-live-team"><img src="'+esc(teamLogo(team.abbr||team.name))+'" alt="'+esc(team.abbr||team.name||'Team')+' logo" loading="lazy"><strong>'+esc(window.fdTeams?window.fdTeams.label(team.abbr||team.name):team.abbr||team.name)+'</strong><b>'+esc(showScore&&n(score)?score:'—')+'</b></div>';
 const ct=(x,opts)=>new Date(x).toLocaleString('en-US',{timeZone:'America/Chicago',...opts});
 let forecasts=[], lockedGames=new Map();
 const favorite=globalThis.fdFanPreferences?.mount($('fd-nfl-favorites'),'nfl',render);
 function projectionFor(g){
  return forecasts.find(p=>{
   const same=(canon(p.home)===canon(g.home.abbr)&&canon(p.away)===canon(g.away.abbr))||(canon(p.away)===canon(g.home.abbr)&&canon(p.home)===canon(g.away.abbr));
   return same&&Math.abs(Date.parse(p.kickoff_utc)-Date.parse(g.date))<12*3600000;
  });
 }
 function card(g,state){
  const live=state==='in',final=state==='post',projection=projectionFor(g),kick=Date.parse(g.date);
  const frozen=lockedGames.get(String(g.id))===kick;
  const label=live?'LIVE':final?'FINAL':(frozen?'LOCKED':'UPCOMING')+(Number.isFinite(kick)?' · '+ct(g.date,{weekday:'short',hour:'numeric',minute:'2-digit',timeZoneName:'short'}):'');
  const actual=live||final, projected=actual?null:scoreboardProjectedPair(projection,g.away.abbr,g.home.abbr);
  const aux=live?(g.status||'In progress'):final?'Final score':projected?'Projected score':'Score projection not available yet';
  const score=actual||!!projected;
  return '<button type="button" class="fd-live-board-card '+(live?'is-live':final?'is-final':'is-upcoming')+'" data-game-id="'+esc(g.id)+'" aria-label="'+esc((live?'Open live matchup: ':final?'Open final matchup: ':'Open matchup: ')+g.away.abbr+' at '+g.home.abbr+(actual?', '+g.away.score+' to '+g.home.score:'') )+'">'+
   '<span class="fd-live-card-kicker"><span class="fd-live-state">'+esc(label)+'</span><span class="fd-live-card-number">'+(projected?'Projection':actual?'Actual':'')+'</span></span>'+
   '<span class="fd-live-scoreline">'+teamMarkup(g.away,projected?.[0]??g.away.score,score)+'<span class="fd-live-at">@</span>'+teamMarkup(g.home,projected?.[1]??g.home.score,score)+'</span>'+
   '<span class="fd-live-card-detail">'+esc(aux)+'</span><span class="fd-live-card-link">View full matchup <b aria-hidden="true">↗</b></span></button>';
 }
 let fallbackById=new Map(),showingForecastFallback=false;
 function render(){
  const all=Array.isArray(window.fdAllGames)?window.fdAllGames:[];
  const feed=window.fdScoreboardFeed||(all.length?'ok':'loading');
  const groups=window.fdScheduleWindow.splitGames(all,Date.now());
  const live=groups.live.sort((a,b)=>Date.parse(a.date)-Date.parse(b.date));
  let upcoming=groups.upcoming.sort((a,b)=>Date.parse(a.date)-Date.parse(b.date));
  const finals=groups.finals.sort((a,b)=>Date.parse(b.date)-Date.parse(a.date));
  fallbackById=new Map();
  showingForecastFallback=false;
  if(feed==='failed'&&!live.length&&!upcoming.length){
   const now=Date.now();
   upcoming=forecasts.filter(p=>Date.parse(p.kickoff_utc)>now).map(p=>{
    const g={id:String(p.game_id),date:p.kickoff_utc,state:'pre',status:'Scheduled',broadcast:'NFL',link:null,
     away:{abbr:canon(p.away),name:canon(p.away),logo:'',score:null,record:''},
     home:{abbr:canon(p.home),name:canon(p.home),logo:'',score:null,record:''}};
    fallbackById.set(String(g.id),g);
    return g;
   }).sort((a,b)=>Date.parse(a.date)-Date.parse(b.date));
   showingForecastFallback=upcoming.length>0;
  }
  const pool=[...live,...upcoming,...finals];
  favorite?.setTeams([...pool.flatMap(g=>[canon(g.away.abbr),canon(g.home.abbr)]),...forecasts.flatMap(g=>[canon(g.away),canon(g.home)])]);
  const filtered=favorite?.isFiltered();
  const chosen=filtered?pool.filter(g=>favorite.matches(canon(g.away.abbr),canon(g.home.abbr))):
    showAllGames?(showingForecastFallback?pool:all.filter(Boolean)):(live.length?live.slice(0,5):upcoming.length?upcoming.slice(0,4):finals.slice(0,4));
  const mode=feed==='loading'&&!all.length?'LIVE SCOREBOARD':live.length?'LIVE NOW':upcoming.length?'UP NEXT':finals.length?'FINAL SCORES':'LIVE SCOREBOARD';
  $('fd-live-board-kicker').textContent=mode+' · NFL WEEK '+(forecasts[0]?.week||'');
  $('fd-live-board-status').textContent=scoreboardStatus({live:live.length,upcoming:showingForecastFallback?0:upcoming.length,finals:finals.length,feed,forecastFallback:showingForecastFallback});
  $('fd-live-board-cards').innerHTML=chosen.length?chosen.map(g=>card(g,g.state)).join('') :'<p class="fd-live-board-empty">'+(filtered?'No favorite teams on this slate. Choose Show all teams to see every game.':'Waiting for the live scoreboard and forecast feeds…')+'</p>';
 }
 root.addEventListener('click',event=>{
  const button=event.target.closest('[data-game-id]');
  if(!button)return;
  const game=(window.fdAllGames||[]).find(g=>String(g.id)===button.dataset.gameId)||fallbackById.get(button.dataset.gameId);
  if(!game)return;
  window.dispatchEvent(new CustomEvent('fd-open-matchup',{detail:game}));
 });
 async function loadForecasts(){
  try{
   const get=async path=>{try{const r=await fetch(path+'?t='+Date.now(),{cache:'no-store'});return r.ok?await r.json():{};}catch{return {};}};
   const [live,locked]=await Promise.all([get('data/live-v2.json'),get('data/game-official-pregame-locks.json')]);
   forecasts=Array.isArray(live.games)?live.games.slice():[];
   lockedGames=new Map((Array.isArray(locked.records)?locked.records:[]).flatMap(row=>{
    const kickoff=Date.parse(row.kickoff_utc),captured=Date.parse(row.captured_at_utc||row.forecast_at_utc);
    return row.game_id!=null&&Number(row.week)===Number(live.week)&&Number.isFinite(kickoff)&&Number.isFinite(captured)&&captured<kickoff?[[String(row.game_id),kickoff]]:[];
   }));
   const ids=new Set(forecasts.map(g=>String(g.game_id||'')));
   for(const row of Array.isArray(locked.records)?locked.records:[]){
    if(Number(row.week)!==Number(live.week)||ids.has(String(row.game_id||'')))continue;
    const kickoff=Date.parse(row.kickoff_utc),captured=Date.parse(row.captured_at_utc||row.forecast_at_utc);
    if(!Number.isFinite(kickoff)||!Number.isFinite(captured)||captured>=kickoff)continue;
    if(!n(row.projected_home_score)||!n(row.projected_away_score))continue;
    forecasts.push({game_id:row.game_id,week:row.week,home:row.home,away:row.away,kickoff_utc:row.kickoff_utc,
     projected_home_score:Number(row.projected_home_score),projected_away_score:Number(row.projected_away_score)});
    ids.add(String(row.game_id));
   }
  }catch(_){}
  render();
 }
 render();
 loadForecasts();
 window.addEventListener('fd-scoreboard-updated',render);
 setInterval(render,15000);
})();
if(typeof module==='object'&&module.exports) module.exports={scoreboardStatus,scoreboardProjectedPair};
