(function(){
 'use strict';
 const root=document.getElementById('fd-weekly-h2h');if(!root)return;
 const esc=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const num=x=>Number(x).toFixed(1);
 const grade=x=>({hit:'Hit',miss:'Miss',push:'Push',no_pick:'No pick',unavailable:'No saved line'}[x]||'No saved line');
 function breakEven(price){
  const n=Number(price);if(!Number.isInteger(n)||Math.abs(n)<100)return null;
  return n<0?100*(-n)/(-n+100):100*100/(n+100);
 }
 const hitCell=(label,x)=>{if(!x)return '<div><span>'+label+'</span><b>—</b><small>Awaiting grading</small></div>';const pct=x.hit_pct==null?'—':num(x.hit_pct)+'%';return '<div><span>'+label+'</span><b>'+pct+'</b><small>'+esc(x.hits)+'–'+esc(x.misses)+' · '+esc(x.pushes)+' push'+(x.no_picks?' · '+esc(x.no_picks)+' no pick':'')+(x.unavailable?' · '+esc(x.unavailable)+' no saved line':'')+'</small></div>';};
 function sideHitCell(items,market,field,side){
  const counts={hit:0,miss:0,push:0};
  for(const d of items||[]){
   if(typeof d.actual!=='number'||!Number.isFinite(d.actual)||typeof d[field]!=='number'||!Number.isFinite(d[field])||typeof d.dk_line!=='number'||!Number.isFinite(d.dk_line))continue;
   const result=d[field+'_pick_result'];if(!['hit','miss','push'].includes(result))continue;
   const edge=market==='game_margin_home'?d[field]+d.dk_line:d[field]-d.dk_line;
   if(Math.abs(edge)<1e-9)continue;
   const pickSide=market==='game_margin_home'?(edge>0?'Home':'Away'):(edge>0?'Over':'Under');
   if(pickSide===side)counts[result]++;
  }
  const n=counts.hit+counts.miss,pct=n?100*counts.hit/n:0;
  return '<div class="fd-h2h-side-rate"><div class="fd-h2h-side-rate-head"><b>'+esc(side==='Home'?'Home team':side==='Away'?'Away team':side)+'</b><strong>'+(n?num(pct)+'%':'—')+'</strong></div>'+(n?'<div class="fd-h2h-side-track" role="img" aria-label="'+esc(num(pct)+' percent hit rate')+'"><i style="width:'+pct.toFixed(1)+'%"></i></div>':'')+'<small>'+(n?counts.hit+' hits · '+counts.miss+' misses':'No graded picks')+(counts.push?' · '+counts.push+' pushes':'')+'</small></div>';
 }
 function trends(items,market,field){
  market=market||'';
  const valid=items.filter(d=>typeof d.actual==='number'&&Number.isFinite(d.actual)&&typeof d[field]==='number'&&Number.isFinite(d[field]));
  if(!valid.length)return '<p>No matched projections yet.</p>';
  const bias=valid.reduce((sum,d)=>sum+d.actual-d[field],0)/valid.length;
  const high=valid.filter(d=>d[field]>d.actual).length,low=valid.filter(d=>d[field]<d.actual).length,exact=valid.length-high-low;
  let unit='units';
  if(market.startsWith('game_'))unit='points';
  else if(market.includes('yards'))unit='yards';
  else if(market.includes('receptions'))unit='receptions';
  else if(market.includes('completions'))unit='completions';
  else if(market.includes('attempts'))unit='attempts';
  const absBias=num(Math.abs(bias));
  let summary;
  if(market==='game_margin_home'){
   summary=Math.abs(bias)<.05?'Home margin was about right':bias<0?'Home team was favored '+absBias+' points too much':'Home team was favored '+absBias+' points too little';
  }else{
   summary=Math.abs(bias)<.05?'Average projection was about right':bias<0?'Projection ran '+absBias+' '+unit+' too high on average':'Projection ran '+absBias+' '+unit+' too low on average';
  }
  const cells={};
  for(const d of valid){
   const line=d.dk_line,result=d[field+'_pick_result'];
   if(typeof line!=='number'||!Number.isFinite(line)||!['hit','miss','push'].includes(result))continue;
   const edge=market==='game_margin_home'?d[field]+line:d[field]-line;
   if(Math.abs(edge)<1e-9)continue;
   const side=market==='game_margin_home'?(edge>0?'Home team':'Away team'):(edge>0?'Over':'Under');
   const size=Math.abs(edge),band=size<2?'Under 2':size<5?'2 to under 5':'5 or more';
   for(const k of [side,band]){if(!cells[k])cells[k]={hit:0,miss:0,push:0};cells[k][result]++;}
  }
  const fmt=k=>{const c=cells[k];if(!c)return '<div><b>'+esc(k)+'</b><span>No graded picks</span></div>';const n=c.hit+c.miss;return '<div><b>'+esc(k)+'</b><span>'+(n?num(100*c.hit/n)+'% hit rate':'No graded picks')+' · '+c.hit+' hits, '+c.miss+' misses'+(c.push?', '+c.push+' pushes':'')+'</span></div>';};
  const sides=market==='game_margin_home'?['Home team','Away team']:['Over','Under'];
  return '<div class="fd-h2h-trend-summary"><strong>'+esc(summary)+'</strong><span>Across '+valid.length+' matched '+(valid.length===1?'result':'results')+'</span></div><div class="fd-h2h-trend-counts"><div><b>Predicted too high</b><span>'+high+'</span></div><div><b>Predicted too low</b><span>'+low+'</span></div><div><b>Exactly right</b><span>'+exact+'</span></div></div><div class="fd-h2h-pick-breakdown"><strong>Pick accuracy against the DraftKings line</strong><p>Hit rate excludes pushes. A pick needs a saved line and a graded result.</p>'+sides.map(fmt).join('')+'</div><details class="fd-h2h-edge-details"><summary>See results by edge size</summary><div>'+['Under 2','2 to under 5','5 or more'].map(fmt).join('')+'</div></details>';
 }
 function emptySide(){
  return {hit:0,miss:0,push:0,no_pick:0,unavailable:0,ungraded:0};
 }
 function propDirectionSummary(weeks){
  const markets=new Map(),seen=new Set();
  for(const week of weeks||[]){
   for(const market of week.markets||[]){
    if(String(market.market||'').startsWith('game_'))continue;
    const key=String(market.market||'unknown');
    if(!markets.has(key))markets.set(key,{label:market.label||key.replace(/_/g,' '),
     regular:{over:emptySide(),under:emptySide(),no_pick:0,unavailable:0,ungraded:0,hit:0,miss:0,push:0},
     ml:{over:emptySide(),under:emptySide(),no_pick:0,unavailable:0,ungraded:0,hit:0,miss:0,push:0},
     paired:{regular_error:0,ml_error:0,n:0}});
    const group=markets.get(key);
    for(const d of market.details||[]){
     const rowKey=[week.season,week.week,d.game_id,key,d.label].join('|');
     if(seen.has(rowKey))continue;
     seen.add(rowKey);
     const lineValid=d.dk_line!==null&&d.dk_line!==undefined&&Number.isFinite(Number(d.dk_line));
     const actualValid=d.actual!==null&&d.actual!==undefined&&Number.isFinite(Number(d.actual));
     const line=lineValid?Number(d.dk_line):NaN,actual=actualValid?Number(d.actual):NaN;
     const projections={regular:d.regular===null||d.regular===undefined?NaN:Number(d.regular),ml:d.ml===null||d.ml===undefined?NaN:Number(d.ml)};
     if(actualValid&&lineValid&&Number.isFinite(projections.regular)&&Number.isFinite(projections.ml)){
      group.paired.regular_error+=Math.abs(actual-projections.regular);
      group.paired.ml_error+=Math.abs(actual-projections.ml);
      group.paired.n++;
     }
     for(const field of ['regular','ml']){
      const model=group[field],projection=projections[field];
      if(!lineValid){model.unavailable++;continue;}
      if(!Number.isFinite(projection)){model.no_pick++;continue;}
      const edge=projection-line;
      if(Math.abs(edge)<1e-9){model.no_pick++;continue;}
      const side=edge>0?'over':'under',counts=model[side];
      let result=d[field+'_pick_result'];
      if(!['hit','miss','push'].includes(result)){
       if(!actualValid){model.ungraded++;continue;}
       const outcome=actual-line;
       result=Math.abs(outcome)<1e-9?'push':((outcome>0)===(side==='over')?'hit':'miss');
      }
      counts[result]++;
      model[result]++;
     }
    }
   }
  }
  if(!markets.size)return '<section class="fd-h2h-prop-summary"><h3>Player prop results</h3><p>No matched player props have been graded yet.</p></section>';
  const rate=count=>{const n=count.hit+count.miss;return n?100*count.hit/n:null;};
  const pct=count=>rate(count)===null?'—':num(rate(count))+'%';
  const unit=key=>key.includes('yards')?'yds':key.includes('receptions')?'recs':key.includes('completions')?'completions':key.includes('attempts')||key.includes('carries')?'attempts':'stats';
  const lead=(a,b,higher)=>{const x=rate(a),y=rate(b);if(x===null||y===null)return 'Not enough data';if(Math.abs(x-y)<0.05)return 'Tied';return (higher?(x>y?'Regular':'ML'):(x<y?'Regular':'ML'))+' model';};
  const missLead=pair=>{if(!pair.n)return 'Not enough matched results';const a=pair.regular_error/pair.n,b=pair.ml_error/pair.n;if(Math.abs(a-b)<0.05)return 'Tied';return (a<b?'Regular':'ML')+' model';};
  const modelCell=(name,count)=>'<div class="fd-h2h-prop-model"><span>'+name+'</span><strong>'+pct(count)+'</strong><small>'+count.hit+' hits / '+(count.hit+count.miss)+' graded'+(count.push?' · '+count.push+' pushes':'')+'</small></div>';
  const rows=[...markets.entries()].map(([key,market])=>{
   const coverage=field=>market[field].no_pick+' no pick · '+market[field].unavailable+' no saved line'+(market[field].ungraded?' · '+market[field].ungraded+' ungraded':'');
   const side=label=>'<section class="fd-h2h-prop-side"><h5>'+label+'</h5><div class="fd-h2h-prop-models">'+modelCell('Regular',market.regular[label.toLowerCase()])+modelCell('ML',market.ml[label.toLowerCase()])+'</div></section>';
   const pair=market.paired,n=pair.n;
   const hitN=count=>count.hit+count.miss;
   const avg=count=>n?num(pair[count+'_error']/n)+' '+unit(key):'—';
   const stat=(name,count)=>'<div class="fd-h2h-prop-overall-stat"><span>'+name+' hit rate</span><strong>'+pct(count)+'</strong><small>'+count.hit+' hits / '+hitN(count)+' decisions</small><div class="fd-h2h-prop-track"><i style="width:'+(rate(count)===null?0:rate(count).toFixed(1))+'%"></i></div></div>';
   return '<article class="fd-h2h-prop-card"><div class="fd-h2h-prop-title"><h4>'+esc(market.label)+'</h4><strong>All graded weeks</strong></div><div class="fd-h2h-prop-overall">'+stat('Regular',market.regular)+stat('ML',market.ml)+'</div><div class="fd-h2h-prop-leaders"><span>Hit-rate lead: <b>'+lead(market.regular,market.ml,true)+'</b></span><span>Average miss: <b>Regular '+avg('regular')+' · ML '+avg('ml')+'</b></span><span>Closer forecast: <b>'+missLead(pair)+'</b></span><small>Average miss uses the same '+n+' props for both models; lower is better.</small></div><div class="fd-h2h-prop-sides">'+side('Over')+side('Under')+'</div><p>Regular: '+coverage('regular')+' · ML: '+coverage('ml')+'</p></article>';
  }).join('');
  return '<section class="fd-h2h-prop-summary" aria-label="Player prop hit rates and forecast errors"><div class="fd-h2h-prop-summary-head"><div><span class="fd-h2h-kicker">PLAYER PROPS</span><h3>Which model picked better?</h3></div><span class="fd-h2h-prop-period">'+(weeks||[]).length+' graded weeks</span></div><p>Hit rate shows how often each model’s Over/Under pick beat the saved DraftKings line. Average miss shows how far the projected stat was from the final stat. The average miss uses the exact same matched props for both models.</p><div class="fd-h2h-prop-grid">'+rows+'</div></section>';
 }
 function render(weeks,index,shadowWeeks,span=1,position='all'){
  const week=weeks[index];
  const options=weeks.map((w,i)=>'<option value="'+i+'"'+(i===index?' selected':'')+'>'+esc(w.season)+' · Week '+esc(w.week)+'</option>').join('');
  const cards=(week.markets||[]).map(m=>{
   const period=weeks.slice(index,index+span).filter(w=>w.season===week.season);
   const allRows=period.flatMap(w=>(w.markets||[]).filter(x=>x.market===m.market).flatMap(x=>x.details||[]));
   const rows=position==='all'||String(m.market||'').startsWith('game_')?allRows:allRows.filter(d=>d.position===position);
   
   const winner=m.winner==='ml'?'Closer forecast: ML':m.winner==='regular'?'Closer forecast: Regular':'Forecasts about even';
   const details=(m.details||[]).map(d=>'<tr><td>'+esc(d.label)+(d.evidence_source==='recovered_pregame_observation'?' · Recovered pregame':'')+'</td><td>'+num(d.actual)+'</td><td>'+((d.dk_line==null)?'—':num(d.dk_line))+'</td><td>'+num(d.regular)+' · '+grade(d.regular_pick_result)+'</td><td>'+num(d.ml)+' · '+grade(d.ml_pick_result)+'</td></tr>').join('');
   return '<article class="fd-h2h-card"><div class="fd-h2h-heading"><h3>'+esc(m.market==='game_margin_home'?'Against the spread':m.label)+'</h3><strong>'+winner+'</strong></div><p>Overall hit rate · all graded picks</p><div class="fd-h2h-values">'+hitCell('Regular',m.regular_hits)+hitCell('ML',m.ml_hits)+'</div><div class="fd-h2h-direction-summary"><h4>Hit rate by side <small>Selected week · pushes excluded</small></h4><div class="fd-h2h-direction-models"><section><h5>Regular model</h5><div class="fd-h2h-direction-sides">'+(m.market==='game_margin_home'?['Home','Away']:['Over','Under']).map(side=>sideHitCell(m.details,m.market,'regular',side)).join('')+'</div></section><section><h5>ML model</h5><div class="fd-h2h-direction-sides">'+(m.market==='game_margin_home'?['Home','Away']:['Over','Under']).map(side=>sideHitCell(m.details,m.market,'ml',side)).join('')+'</div></section></div></div>'+(String(m.market||'').startsWith('game_')?'<div class="fd-h2h-values"><div><span>Regular avg. miss</span><b>'+num(m.regular_mae)+'</b></div><div><span>ML avg. miss</span><b>'+num(m.ml_mae)+'</b></div></div>':'')+'<p>'+esc(m.samples)+' matched result'+(m.samples===1?'':'s')+'</p><details class="fd-h2h-trends"><summary>Was the projection usually too high or too low?</summary><p class="fd-h2h-trends-help">Compare each saved projection with the final result. “Too high” means the model predicted more than happened.</p><h4>Regular model</h4>'+trends(rows,m.market,'regular')+'<h4>ML model</h4>'+trends(rows,m.market,'ml')+'</details><details><summary>See individual results</summary><div class="fd-h2h-scroll"><table><thead><tr><th>Game or player</th><th>Actual</th><th>DK line</th><th>Regular · result</th><th>ML · result</th></tr></thead><tbody>'+details+'</tbody></table></div></details></article>';
  }).join('');
  const shadowWeek=(shadowWeeks||[]).find(w=>w.season===week.season&&w.week===week.week);
  const shadows=(shadowWeek?.markets||[]).map(m=>'<article class="fd-h2h-card"><div class="fd-h2h-heading"><h3>'+esc(m.market==='game_margin_home'?'Game margin':'Game total')+' · Saved ML shadow</h3></div><div class="fd-h2h-values"><div><span>Regular avg. miss</span><b>'+num(m.regular_mae)+'</b></div><div><span>ML shadow avg. miss</span><b>'+num(m.shadow_mae)+'</b></div></div><p>'+esc(m.samples)+' saved game locks · Includes early locks</p><details><summary>See individual results</summary><div class="fd-h2h-scroll"><table><thead><tr><th>Game</th><th>Actual</th><th>Regular</th><th>ML shadow</th></tr></thead><tbody>'+(m.details||[]).map(d=>'<tr><td>'+esc(d.game_id)+'</td><td>'+num(d.actual)+'</td><td>'+num(d.regular)+'</td><td>'+num(d.shadow)+'</td></tr>').join('')+'</tbody></table></div></details></article>').join('');
  root.innerHTML='<div class="fd-h2h-top"><div><span class="fd-h2h-kicker">SAVED PREGAME FORECASTS</span><h2>Regular vs ML: pick results</h2></div><label>Week <select id="fd-h2h-week">'+options+'</select></label></div><p class="fd-h2h-intro">Hit rate = hits ÷ (hits + misses), using saved pregame lines. Pushes are excluded. Every eligible pick counts, regardless of edge; hit rate is not the same as profit.</p><p class="fd-h2h-intro">Game score forecasts also show average miss below.</p>'+propDirectionSummary(weeks)+'<div class="fd-h2h-grid">'+(cards||'<p>Waiting for matched, finalized results.</p>')+'</div>'+(shadows?'<h3>Saved game-lock ML shadows</h3><p class="fd-h2h-intro">These estimates were saved with the game forecast. They may differ from the selected ML card model.</p><div class="fd-h2h-grid">'+shadows+'</div>':'')+'<p class="fd-h2h-intro">Only verified saved pairs are included. Player results appear after final stats are graded; early weeks may be incomplete.</p>';
  const intro=root.querySelector('.fd-h2h-intro');
  if(intro&&typeof document.createElement==='function'){
   const note=document.createElement('p');note.textContent='These filters affect the expanded high/low breakdowns only. Hit-rate cards above show the selected week. Positions without a verified saved position are excluded; game totals are unchanged.';
   const selector=document.createElement('label');selector.textContent='Trend window ';const select=document.createElement('select');select.innerHTML='<option value="1">Selected week</option><option value="4">Selected week + up to 3 earlier graded weeks</option>';select.value=String(span);selector.appendChild(select);
   const positionLabel=document.createElement('label');positionLabel.textContent=' Player position ';const positionSelect=document.createElement('select');positionSelect.innerHTML='<option value="all">All positions</option><option value="QB">QB</option><option value="RB">RB</option><option value="WR">WR</option><option value="TE">TE</option>';positionSelect.value=position;positionLabel.appendChild(positionSelect);
   const controls=document.createElement('details');controls.className='fd-h2h-trend-controls';const controlsTitle=document.createElement('summary');controlsTitle.textContent='Trend filters & odds calculator';controls.appendChild(controlsTitle);controls.appendChild(note);controls.appendChild(selector);controls.appendChild(positionLabel);
   const oddsLabel=document.createElement('label');oddsLabel.textContent='Compare with American odds ';const odds=document.createElement('input');odds.type='number';odds.placeholder='e.g. -110';odds.inputMode='numeric';oddsLabel.appendChild(odds);const rate=document.createElement('span');rate.textContent='Break-even uses your entered odds, not saved historical prices.';oddsLabel.appendChild(rate);controls.appendChild(oddsLabel);intro.after(controls);odds.addEventListener('input',()=>{const value=breakEven(odds.value);rate.textContent=value===null?'Enter valid American odds (−100 or lower, or +100 or higher).':'Break-even: '+num(value)+'% at your entered odds; not historical profit.';});
   select.addEventListener('change',e=>render(weeks,index,shadowWeeks,Number(e.target.value),position));
   positionSelect.addEventListener('change',e=>render(weeks,index,shadowWeeks,span,e.target.value));
  }
  root.querySelector('#fd-h2h-week').addEventListener('change',e=>render(weeks,Number(e.target.value),shadowWeeks,span,position));
 }
 fetch('data/weekly-card-comparison.json?t='+Date.now(),{cache:'no-store'}).then(r=>r.ok?r.json():null).then(d=>{
  if(!d||!Array.isArray(d.weeks)||!d.weeks.length){root.innerHTML='<h2>Regular vs ML: pick results</h2><p>Waiting for matching saved forecasts and final results.</p>';return;}
  render(d.weeks,0,d.game_shadow_comparisons);
 }).catch(()=>{root.innerHTML='<h2>Regular vs ML: pick results</h2><p>Results are temporarily unavailable.</p>';});
})();



