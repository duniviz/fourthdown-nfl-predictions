/* Read-only display of saved pre-lock projection histories. */
window.FDProjectionChanges=(()=>{
 let data={games:{},players:{}};
 const ready=fetch('data/projection-changes.json?t='+Date.now(),{cache:'no-store'}).then(r=>r.ok?r.json():null).then(x=>{if(x&&x.schema_version===1)data=x;}).catch(()=>{});
 const esc=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const aliases={player_pass_yds:'passing_yards',player_passing_yards:'passing_yards',player_rush_yds:'rushing_yards',player_rushing_yards:'rushing_yards',player_rec_yds:'receiving_yards',player_reception_yds:'receiving_yards',player_receiving_yards:'receiving_yards',player_pass_completions:'completions',player_rush_attempts:'carries',rush_attempts:'carries',player_receptions:'receptions'};
 const market=x=>aliases[String(x||'').toLowerCase()]||String(x||'').toLowerCase();
 const date=x=>{const d=new Date(x);return Number.isFinite(d.getTime())?d.toLocaleString('en-US',{timeZone:'America/Chicago',month:'short',day:'numeric',hour:'numeric',minute:'2-digit',timeZoneName:'short'}):'time unavailable';};
 const fmt=x=>Number(x).toFixed(1);
 const isNum=x=>x!==null&&x!==undefined&&x!==''&&Number.isFinite(Number(x));
 const same=(a,b)=>isNum(a)&&isNum(b)&&Math.abs(Number(a)-Number(b))<0.051;
 const block=(summary,rows)=>'<details class="fd-changes"><summary>'+summary+'</summary><div class="fd-changes-body">'+rows+'<p>Saved pregame forecasts · Central Time. The reason for a change was not recorded. A difference is not evidence of its cause.</p></div></details>';
 const gameEmpty=reason=>block("What changed in our forecast",'<p>'+esc(reason)+'</p><p>Starter and injury reports do not retain comparable earlier status for this game.</p>');
 const versionRows=(v,p)=>{const cutoff=Date.parse(p?.kickoff_utc),shown=Date.parse(p?.forecast_at_utc||p?.forecast_captured_at_utc||p?.published_at_utc);return (Array.isArray(v)?v:[]).filter(x=>{const t=Date.parse(x.at);return Number.isFinite(t)&&t<=Date.now()&&(!Number.isFinite(cutoff)||t<cutoff)&&(!Number.isFinite(shown)||t<=shown);}).sort((a,b)=>Date.parse(a.at)-Date.parse(b.at));};
 function player(p){
  if(!p||!p.game_id||!p.player_id)return '';
  const key=[p.game_id,p.player_id,market(p.stat_key||p.market_key)].join('|'),v=versionRows(data.players?.[key],p);
  if(!v.length)return '';
  const last=v[v.length-1];if(!same(last.value,p.projection))return '';
  const prior=v[v.length-2],summary=prior?'Projection changed: '+fmt(prior.value)+' → '+fmt(last.value)+' · '+date(last.at):'First saved projection · '+date(last.at);
  if(!prior)return '';
  const delta=Number(last.value)-Number(prior.value);
  const minDelta=['passing_yards','rushing_yards','receiving_yards'].includes(market(p.stat_key||p.market_key))?2:1;
  if(Math.abs(delta)<minDelta)return '';
  const diff=Number(delta.toFixed(1));
  const badge=diff>0?'<span class="fd-move-badge">↑ +'+fmt(diff)+'</span>':'<span class="fd-move-badge is-down">↓ −'+fmt(Math.abs(diff))+'</span>';
  return block(esc(summary)+badge,v.slice().reverse().map(x=>'<div>'+esc(date(x.at))+' · <strong>'+esc(fmt(x.value))+'</strong></div>').join(''));
 }
 function game(p){
  if(!p?.game_id)return gameEmpty("No matching saved forecast history is available.");
  const v=versionRows(data.games?.[p.game_id],p).filter(x=>isNum(x.home)&&isNum(x.away));
  if(!v.length)return gameEmpty("No prior saved forecast is available for this matchup.");
  const last=v[v.length-1];
  if(!same(last.home,p.projected_home_score)||!same(last.away,p.projected_away_score))return gameEmpty("The forecast shown does not yet match a saved comparison snapshot.");
  const prior=v[v.length-2];if(!prior||Date.parse(prior.at)>=Date.parse(last.at))return gameEmpty("Only one matching forecast snapshot is saved.");
  const format=x=>esc(p.away)+' '+fmt(x.away)+' · '+esc(p.home)+' '+fmt(x.home);
  const margin=x=>{const n=Number(x.home)-Number(x.away);return n===0?'Even':esc(n>0?p.home:p.away)+' by '+fmt(Math.abs(n));};
  const total=x=>fmt(Number(x.home)+Number(x.away));
  const stable=same(prior.home,last.home)&&same(prior.away,last.away);
  const summary="What changed in our forecast"+(stable?" · No score change":"");
  const row=(label,a,b)=>'<div><strong>'+label+'</strong> '+a+' → '+b+'</div>';
  return block(summary,'<p>'+esc(date(prior.at))+' → '+esc(date(last.at))+' (latest saved score matching this display)</p>'+
    row('Score',format(prior),format(last))+row('Implied margin',margin(prior),margin(last))+
    row('Combined points',total(prior),total(last))+'<p>Margin and total use the saved team-score values. Earlier injury and starter statuses are not retained for a like-for-like change comparison. See the separate reports and DraftKings history where available.</p>');
 }
 return {ready,player,game};
})();
