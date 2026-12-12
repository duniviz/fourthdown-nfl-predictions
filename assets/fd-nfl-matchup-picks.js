/* Display-only NFL matchup comparison. No forecasts or lines are rewritten. */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory(require('./fd-nfl-plausible-score'));
  else root.FDMatchupPicks = factory(root.FDNFLPlausibleScore);
})(typeof globalThis !== 'undefined' ? globalThis : this, function (score) {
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
      {text:margin > 0 ? h : a, detail:'Projected winner'};
    let ats = !marginKnown ? unavailable(label + ' margin not published') : unavailable('No verified DK spread');
    if (marginKnown && spread !== null) {
      const diff = margin + spread;
      ats = Math.abs(diff) < marketEpsilon ? neutral('Matches the DK spread') :
        {text:(diff > 0 ? h : a) + ' ' + signed(diff > 0 ? spread : -spread), detail:Math.abs(diff).toFixed(1) + ' pt edge'};
    }
    let ou = total === null ? unavailable(label + ' total not published') : unavailable('No verified DK total');
    if (total !== null && line !== null) {
      const diff = total - line;
      ou = Math.abs(diff) < marketEpsilon ? neutral('Matches the DK total') :
        {text:(diff > 0 ? 'Over ' : 'Under ') + postedTotal(line), detail:Math.abs(diff).toFixed(1) + ' pt edge'};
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
      regularExample, mlExample,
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

  function render(forecast, lines, ml = {}) {
    if (!forecast) return '';
    const data = build(forecast, lines, ml);
    const labels = ['Winner','Spread','Over/Under'];
    const notes = ['',data.spread,data.line];
    const fullLabels = ['Winner','ATS vs DK spread','Over / under vs DK total'];
    const cell = pick => '<td><strong>' + escape(pick.text) + '</strong><small>' + escape(pick.detail) + '</small></td>';
    const rows = labels.map((label,i) => '<tr data-market="'+['winner','spread','total'][i]+'"><th scope="row" aria-label="'+fullLabels[i]+'"><strong>' + label + '</strong>' + (notes[i]?'<small>'+escape(notes[i])+'</small>':'') + '</th>' +
        cell(data.regular[i]) + cell(data.ml[i]) + '</tr>').join('');
    const quoteAt = Date.parse(lines?.captured_at_utc || ''), kick = Date.parse(forecast.kickoff_utc || '');
    const at = Number.isFinite(quoteAt) ? new Date(quoteAt).toLocaleString('en-US',{timeZone:'America/Chicago'}) + ' CT' : null;
    const older = at && Number.isFinite(kick) && kick - quoteAt > 2*3600000;
    const notesText = (data.active ? 'ML active for both markets.' : 'ML is a separate research comparison.') + ' Example scores are historical score combinations that fit the picks; they are not exact-score predictions.';
    return '<section class="fd-game-market fd-ml-game-card fd-matchup-picks" aria-label="NFL model picks">' +
      '<div class="fd-matchup-picks-heading"><small>FOURTHDOWN · MODEL COMPARISON</small><h3>Game picks</h3></div>' +
      '<table class="fd-matchup-picks-table"><thead><tr><th scope="col">Market</th>' +
      '<th scope="col" class="fd-matchup-picks-regular">Our model<small>Regular</small></th>' +
      '<th scope="col" class="fd-matchup-picks-ml">ML model<small>'+(data.active?'Active':'Research')+'</small></th></tr></thead>' +
      '<tbody><tr class="fd-matchup-picks-scores"><th scope="row">Example score</th><td><strong>' +
      escape(data.regularScore || 'Unavailable') + '</strong></td><td><strong>' + escape(data.mlScore || 'Unavailable') +
      '</strong></td></tr>' + rows + '</tbody></table><p class="fd-ml-note">'+notesText+
      (at?' · DK snapshot: '+escape(at):'')+(older?' · Older quote, not a closing line.':'')+'</p></section>';
  }

  return {build, render};
});
