/* Display-only, verified future-slate expanded ML margin. */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else {
    root.FDExpandedNFLMargin = factory();
    const prune = () => root.FDExpandedNFLMargin.prune(root.document);
    root.setInterval(prune, 1000);
    root.document.addEventListener('visibilitychange', prune);
  }
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  'use strict';
  const MODEL = 'research_efficiency_ridge_v1';
  const LEAD = 30 * 60000, MAX_AGE = 72 * 3600000;
  const esc = value => String(value).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  function time(value) {
    if (typeof value !== 'string' || !/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d)$/.test(value)) return NaN;
    return Date.parse(value);
  }
  const validId = id => typeof id === 'string' && id.length > 0;
  const fresh = (stamp, now) => Number.isFinite(stamp) && stamp <= now && now - stamp <= MAX_AGE;
  function create(feed, live, label = x => x) {
    const empty = () => '';
    if (!feed || !live || feed.schema_version !== 1 || feed.status !== 'verified_future_slate' ||
        feed.model !== MODEL || feed.minimum_lead_minutes !== 30 ||
        typeof feed.source_commit !== 'string' || !/^[0-9a-f]{40}$/i.test(feed.source_commit) ||
        !Number.isInteger(live.season) || !Number.isInteger(live.week) ||
        feed.target_season !== live.season || feed.target_week !== live.week ||
        !Array.isArray(feed.games) || !Array.isArray(live.games)) return empty;
    const generated = time(feed.generated_at_utc), source = time(feed.source_forecast_at_utc);
    const liveAt = time(live.generated_at_utc);
    if (![generated, source, liveAt].every(Number.isFinite) || source > generated || source > liveAt) return empty;
    const matching = new Map(), duplicates = new Set();
    for (const raw of live.games) {
      if (!raw || !validId(raw.game_id)) continue;
      if (matching.has(raw.game_id)) duplicates.add(raw.game_id);
      matching.set(raw.game_id, raw);
    }
    const rows = new Map(), rowDuplicates = new Set();
    for (const row of feed.games) {
      if (!row || !validId(row.game_id)) continue;
      if (rows.has(row.game_id)) rowDuplicates.add(row.game_id);
      rows.set(row.game_id, row);
    }
    return function render(p, now = Date.now()) {
      if (!Number.isFinite(now) || !fresh(generated, now) || !fresh(source, now) ||
          !fresh(liveAt, now) || !p || !validId(p.game_id) ||
          duplicates.has(p.game_id) || rowDuplicates.has(p.game_id)) return '';
      const raw = matching.get(p.game_id), row = rows.get(p.game_id);
      if (!raw || !row || raw.season !== live.season || raw.week !== live.week ||
          p.season !== live.season || p.week !== live.week ||
          typeof raw.home !== 'string' || typeof raw.away !== 'string' ||
          !raw.home || !raw.away || raw.home === raw.away ||
          row.home !== raw.home || row.away !== raw.away ||
          p.home !== label(raw.home) || p.away !== label(raw.away)) return '';
      const kickoff = time(raw.kickoff_utc), predicted = time(row.forecast_at_utc);
      if (!Number.isFinite(kickoff) || time(row.kickoff_utc) !== kickoff ||
          time(p.kickoff_utc) !== kickoff || now >= kickoff ||
          !fresh(predicted, now) || predicted < source || predicted > generated ||
          generated > kickoff - LEAD ||
          typeof row.projected_margin_home !== 'number' || !Number.isFinite(row.projected_margin_home) ||
          !Number.isInteger(row.training_rows) || row.training_rows <= 0 ||
          typeof row.pbp_prior_coverage !== 'number' || !Number.isFinite(row.pbp_prior_coverage) ||
          row.pbp_prior_coverage < 0.6 || row.pbp_prior_coverage > 1) return '';
      const margin = row.projected_margin_home;
      const magnitude = Math.abs(margin);
      const points = magnitude < 0.05 ? '<0.1' : magnitude.toFixed(1);
      const value = margin === 0 ? 'Projected tie' : (margin > 0 ? p.home : p.away) + ' by ' + points + ' pts';
      const expires = Math.min(kickoff, source + MAX_AGE, generated + MAX_AGE, predicted + MAX_AGE, liveAt + MAX_AGE);
      return '<div class="fd-game-ml-preview" data-fd-expanded-margin-until="' + expires + '" aria-label="Expanded ML margin, research only">' +
        '<strong>Expanded ML margin</strong><span>' + esc(value) + '</span>' +
        '<small>Research only · separate from current ML projections and official picks.</small></div>';
    };
  }
  function prune(document, now = Date.now()) {
    for (const card of document.querySelectorAll('[data-fd-expanded-margin-until]')) {
      const expires = Number(card.getAttribute('data-fd-expanded-margin-until'));
      if (!Number.isFinite(expires) || now >= expires) card.remove();
    }
  }
  return {create, prune};
});
