/* Display-only NFL matchup comparison. No forecasts or lines are rewritten. */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory(require('./fd-nfl-plausible-score'),require('./fd-matchup-analysis'));
  else root.FDMatchupPicks = factory(root.FDNFLPlausibleScore,root.FDMatchupAnalysis);
})(typeof globalThis !== 'undefined' ? globalThis : this, function (score,analysis) {
  'use strict';
  const escape = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const number = v => typeof v === 'number' || (typeof v === 'string' && v.trim() !== '')
    ? (Number.isFinite(Number(v)) ? Number(v) : null) : null;
  const validTotal = v => { const n = number(v); return n !== null && n >= 0 ? n : null; };
  const signed = v => v === 0 ? 'PK' : (v > 0 ? '+' : '') + v.toFixed(1);
  const postedTotal = v => v.toFixed(1);
  const unavailable = reason => ({text:'Unavailable', detail:reason});
  const neutral = reason => ({text:'No lean', detail:reason});
  const marketEpsilon = 0.000001;

  function marketPicks(forecast, margin, total, spread, line, label) {
    const h = forecast.home, a = forecast.away;
    const marginKnown = margin !== null;
    const winner = !marginKnown ? unavailable(label + ' margin not published') :
      Math.abs(margin) < marketEpsilon ? neutral('Projected tie') :
      {text:margin > 0 ? h : a, detail:'Projected by '+Math.abs(margin).toFixed(1)+' pts', side:margin > 0 ? 'home' : 'away'};
    let ats = !marginKnown ? unavailable(label + ' margin not published') : unavailable('No verified DK spread');
    if (marginKnown && spread !== null) {
      const diff = margin + spread;
      ats = Math.abs(diff) < marketEpsilon ? neutral('Matches the DK spread') :
        {text:(diff > 0 ? h : a) + ' ' + signed(diff > 0 ? spread : -spread), detail:Math.abs(diff).toFixed(1) + ' pt gap', side:diff > 0 ? 'home' : 'away'};
    }
    let ou = total === null ? unavailable(label + ' total not published') : unavailable('No verified DK total');
    if (total !== null && line !== null) {
      const diff = total - line;
      ou = Math.abs(diff) < marketEpsilon ? neutral('Matches the DK total') :
        {text:(diff > 0 ? 'Over ' : 'Under ') + postedTotal(line), detail:Math.abs(diff).toFixed(1) + ' pt gap', side:diff > 0 ? 'over' : 'under'};
    }
    return [winner, ats, ou];
  }

  function displayScores(forecast, example) {
    return example ? forecast.away + ' ' + example.away + ' · ' + forecast.home + ' ' + example.home : null;
  }

  function build(forecast, lines, ml) {
    const hs = number(forecast.projected_home_score), as = number(forecast.projected_away_score);
    const margin = number(forecast.projected_margin_home) ?? (hs !== null && as !== null ? hs - as : null);
    const total = validTotal(forecast.projected_total) ?? (hs !== null && as !== null ? validTotal(hs + as) : null);
    const mlMargin = number(ml.game_margin_home?.candidate), mlTotal = validTotal(ml.game_total?.candidate);
    const spread = number(lines?.home_spread), line = validTotal(lines?.total);
    const regularExample=score.choose({margin,total,spread,line});
    const mlExample=score.choose({margin:mlMargin,total:mlTotal,spread,line});
    return {
      regularExample, mlExample, regularTotal:total, mlTotal,
      regular:marketPicks(forecast,margin,total,spread,line,'Regular'),
      ml:marketPicks(forecast,mlMargin,mlTotal,spread,line,'ML'),
      regularScore:displayScores(forecast,regularExample),
      mlScore:displayScores(forecast,mlExample),
      spread:spread === null ? 'Line unavailable' : 'DK: '+forecast.home+' '+signed(spread),
      line:line === null ? 'Line unavailable' : 'DK: '+postedTotal(line),
      active:Boolean(ml.game_margin_home?.active && ml.game_total?.active &&
          !ml.game_margin_home?.comparison_week && !ml.game_total?.comparison_week),
    };
  }

  const markets=['winner','spread','total'];
  const price = n => Number.isInteger(n)&&Math.abs(n)>=100 ? ' ('+(n>0?'+':'')+n+')' : '';
  function quoteText(lines,market,timeBase){
    const atRaw=lines?.[(market==='winner'?'moneyline':market==='spread'?'home_spread':'total')+'_verified_at']
         ??(market==='winner'?null:lines?.captured_at_utc);
    const at=Date.parse(atRaw||'');
    if(!Number.isFinite(at)||at>timeBase)return '';
    const time=new Intl.DateTimeFormat('en-US',{month:'numeric',day:'numeric',hour:'numeric',minute:'2-digit',timeZone:'America/Chicago'}).format(at);
    const minutes=Math.floor((timeBase-at)/60000);
    const age=minutes>=60?Math.floor(minutes/60)+'h old':minutes<1?'just checked':minutes+'m old';
    return '<small class="fd-matchup-quote-time">DK checked <time datetime="'+escape(atRaw)+'">'+escape(time)+' CT</time> · '+age+'</small>';
  }

  function simNote(pick,key,snapshot,model,lines){
    if(!pick.side||snapshot?.draws!==10000)return '';
    if((key==='spread'&&number(snapshot?.line?.home_spread)!==number(lines?.home_spread))||
       (key==='total'&&number(snapshot?.line?.total)!==number(lines?.total)))return '';
    const stats=snapshot?.models?.[model]?.[key];
    const names=key==='total'?['over','under']:['home','away'];
    const other=names.find(x=>x!==pick.side);
    if(!stats||!Number.isInteger(stats[pick.side])||!Number.isInteger(stats[other]))return '';
    const conflict=stats[other]>stats[pick.side];
    const e=key==='winner'?snapshot?.models?.[model]?.winner_estimate:null;
    if(e?.method==='nfl-ot-winner-v1'&&Number.isFinite(e[pick.side])&&e[pick.side]>=0&&e[pick.side]<=1)
      return '<small class="fd-matchup-sim-chance">Win estimate (OT adjusted): '+(100*e[pick.side]).toFixed(1)+'%</small>'+
        (conflict?'<small class="fd-matchup-sim-disagreement">Simulation favors the other side</small>':'');
    return '<small class="fd-matchup-sim-chance">Simulated chance: '+(stats[pick.side]/100).toFixed(1)+'%</small>'+
      (conflict?'<small class="fd-matchup-sim-disagreement">Simulation favors the other side</small>':'');
  }

  function render(forecast, lines, ml = {}, simulation=null, now=Date.now()) {
    if (!forecast) return '';
    const data = build(forecast, lines, ml);
    const scoreBand=analysis?.scoreBand(forecast,{regular:data.regularExample,ml:data.mlExample},simulation,{nfl:true,totals:{regular:data.regularTotal,ml:data.mlTotal}})||'';
    const labels = ['Winner','Spread','Over/Under'];
    const kick=Date.parse(forecast.kickoff_utc||'');
    const timeBase=Number.isFinite(kick)?Math.min(now,kick):now;
    const fullLabels = ['Winner','ATS vs DK spread','Over / under vs DK total'];
    const pricedFor=(model,key)=>{
      const side=model.side;
      if(!side)return '';
      if(key==='winner')return price(lines?.[side+'_moneyline_price']);
      if(key==='spread')return price(lines?.[side+'_spread_price']);
      return price(lines?.[side+'_price']);
    };
    const cell = (pick,key,model) => '<td><strong>' + escape(pick.text) + '</strong>' +
       (pricedFor(pick,key)?'<span class="fd-matchup-price">'+pricedFor(pick,key)+'</span>':'')+
       '<small>' + escape(pick.detail) + '</small>'+simNote(pick,key,simulation,model,lines)+'</td>';
    const notes=['',data.spread,data.line];
    const rows = labels.map((label,i) => {
      const key=markets[i];
      return '<tr data-market="'+key+'"><th scope="row" aria-label="'+fullLabels[i]+'"><strong>' + label + '</strong>' +
        (notes[i]?'<small>'+escape(notes[i])+'</small>':'')+quoteText(lines,key,timeBase)+'</th>' +
        cell(data.regular[i],key,'regular') + cell(data.ml[i],key,'ml') + '</tr>';
    }).join('');
    const notesText = (data.active ? 'ML active for both markets.' : 'ML is a separate research comparison.') + ' Model leans use point projections; spread and total chances count outcomes in 10,000 runs. NFL win estimates adjust for overtime when supported. Example scores are historical score combinations that fit the picks; they are not exact-score predictions.';
    return '<section class="fd-game-market fd-ml-game-card fd-matchup-picks" aria-label="NFL model picks">' +
      scoreBand+'<div class="fd-matchup-picks-heading"><small>FOURTHDOWN · MODEL COMPARISON</small><h3>Game picks</h3></div>' +
      '<table class="fd-matchup-picks-table" role="table"><thead><tr><th scope="col">Market</th>' +
      '<th scope="col" class="fd-matchup-picks-regular">Our model<small>Model lean</small></th>' +
      '<th scope="col" class="fd-matchup-picks-ml">ML model<small>Model lean</small></th></tr></thead>' +
      '<tbody>' + (scoreBand?'':'<tr class="fd-matchup-picks-scores"><th scope="row">Example score</th><td><strong>' +
      escape(data.regularScore || 'Unavailable') + '</strong></td><td><strong>' + escape(data.mlScore || 'Unavailable') +
      '</strong></td></tr>') + rows + '</tbody></table>' +
      '<p class="fd-ml-note"><a href="https://www.actionnetwork.com/nfl/public-betting" target="_blank" rel="noopener noreferrer">Public Lean: NFL betting splits</a> · Action Network’s multi-book sample; game availability varies.</p>' +
      '<p class="fd-ml-note">'+notesText+'</p></section>';
  }

  return {build, render};
});
